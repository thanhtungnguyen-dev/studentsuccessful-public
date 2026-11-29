"""Bounded cached Robots Exclusion Protocol gate for public collection.

RFC 9309 is the parsing/cache basis. Access errors are deliberately more
conservative than its optional 4xx allowance; only reviewed documented public
API routes may use an unavailable-policy exception. Explicit Disallow always
wins. This is an access gate, not evidence of employer ownership or permission
for redistribution/recurring collection.
"""

from __future__ import annotations

import fnmatch
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote, unquote_to_bytes, urlsplit, urlunsplit

import httpx

from backend.app.ingestion.source_permissions import documented_public_api

USER_AGENT = "StudentSuccessful/2 public-job-collector"
PRODUCT_TOKEN = "studentsuccessful"
MAX_ROBOTS_BYTES = 512 * 1024
MAX_POLICY_RULES = 2048
MAX_POLICY_LINE = 4096
MAX_CACHED_HOSTS = 64
POLICY_TTL_SECONDS = 3600
FAILURE_TTL_SECONDS = 60
DEFAULT_CRAWL_DELAY = 1.0
MAX_CRAWL_DELAY = 10.0
_VOID = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-._~")


class SourcePermissionError(ValueError):
    def __init__(self, reason: str, *, retry_after_seconds: float | None = None, status_code: int | None = None):
        super().__init__(reason)
        self.reason = reason
        self.retry_after_seconds = retry_after_seconds
        self.status_code = status_code


def _octets(value: str) -> str:
    """Normalize unreserved %-encoded octets; retain reserved path separators."""
    value = quote(value, safe="/:?@!$&'()*+,;=-._~%")
    parts, index = [], 0
    while index < len(value):
        if value[index] == "%" and index+2 < len(value):
            try:
                byte = int(value[index+1:index+3], 16)
            except ValueError:
                pass
            else:
                char = chr(byte)
                parts.append(char if char in _VOID else f"%{byte:02X}")
                index += 3
                continue
        parts.append(value[index])
        index += 1
    return "".join(parts)


def retry_after_seconds(value: str | None) -> float | None:
    if not value:
        return None
    try:
        delay = float(int(value))
    except (ValueError, OverflowError):
        try:
            parsed = parsedate_to_datetime(value)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            delay = (parsed-datetime.now(timezone.utc)).total_seconds()
        except (TypeError, ValueError, OverflowError):
            return None
    return max(0.0, delay) if delay < float("inf") else None


@dataclass(frozen=True)
class RobotsRules:
    rules: tuple[tuple[bool, str], ...] = ()
    crawl_delay: float = DEFAULT_CRAWL_DELAY
    unavailable_status: int | None = None
    denied_reason: str | None = None
    retry_after_seconds: float = FAILURE_TTL_SECONDS
    status_code: int | None = None

    def can_fetch(self, url: str) -> bool:
        if self.denied_reason:
            return False
        if self.unavailable_status is not None:
            return documented_public_api(url) is not None
        parts = urlsplit(url)
        path = _octets((parts.path or "/") + ("?"+parts.query if parts.query else ""))
        matches = []
        for allow, raw_pattern in self.rules:
            pattern = _octets(raw_pattern)
            anchored = pattern.endswith("$")
            pattern = pattern[:-1] if anchored else pattern
            # fnmatch's implementation avoids exponential .* backtracking.
            # Only '*' is a REP wildcard; '?' and '[' are URL literals.
            glob = pattern.replace("[", "[[]").replace("?", "[?]") + ("" if anchored else "*")
            if fnmatch.fnmatchcase(path, glob):
                length = len(unquote_to_bytes(pattern.replace("*", "")))
                matches.append((length, allow))
        return max(matches)[1] if matches else True


def parse_robots(body: bytes) -> RobotsRules:
    if len(body) > MAX_ROBOTS_BYTES:
        return RobotsRules(denied_reason="SOURCE_ROBOTS_OVERSIZED")
    try:
        text = body.decode("utf-8-sig")
    except UnicodeDecodeError:
        return RobotsRules(denied_reason="SOURCE_ROBOTS_MALFORMED")
    # Authentication/challenge pages sometimes return 200 at /robots.txt.
    # Treating their unrecognized HTML as an empty policy would allow a crawl.
    if text.lstrip().startswith(("<", "{", "[")):
        return RobotsRules(denied_reason="SOURCE_ROBOTS_MALFORMED")
    groups, agents, rules, delay = [], [], [], DEFAULT_CRAWL_DELAY
    entries = 0
    seen_rules = False
    for line in text.splitlines():
        if len(line) > MAX_POLICY_LINE:
            return RobotsRules(denied_reason="SOURCE_ROBOTS_MALFORMED")
        line = line.split("#", 1)[0]
        if ":" not in line:
            continue
        name, value = (part.strip() for part in line.split(":", 1))
        name = name.casefold()
        if name == "user-agent":
            if seen_rules:
                groups.append((agents, rules, delay))
                agents, rules, delay, seen_rules = [], [], DEFAULT_CRAWL_DELAY, False
            if value:
                agents.append(value.casefold())
        elif agents and name in {"allow", "disallow"}:
            seen_rules = True
            if value:
                entries += 1
                if entries > MAX_POLICY_RULES:
                    return RobotsRules(denied_reason="SOURCE_ROBOTS_OVERSIZED")
                rules.append((name == "allow", value))
        elif agents and name == "crawl-delay":
            seen_rules = True
            try:
                parsed_delay = float(value)
                if parsed_delay < 0 or not parsed_delay < float("inf"):
                    raise ValueError()
                delay = max(DEFAULT_CRAWL_DELAY, parsed_delay)
            except ValueError:
                return RobotsRules(denied_reason="SOURCE_ROBOTS_MALFORMED")
    if agents:
        groups.append((agents, rules, delay))
    matches = []
    for names, group_rules, group_delay in groups:
        specificity = max((len(name) if name != "*" else 0 for name in names
                           if name == "*" or name in PRODUCT_TOKEN), default=-1)
        if specificity >= 0:
            matches.append((specificity, group_rules, group_delay))
    if not matches:
        return RobotsRules()
    best = max(item[0] for item in matches)
    selected = [item for item in matches if item[0] == best]
    return RobotsRules(tuple(rule for _, group, _ in selected for rule in group),
                       max(item[2] for item in selected))


@dataclass
class _AuthorityState:
    lock: threading.RLock = field(default_factory=threading.RLock)
    policy: RobotsRules | None = None
    expires: float = 0
    last_request: float = 0
    references: int = 0


class SourcePolicyCache:
    """Per-authority single-flight policy loads, finite memory and crawl pacing."""

    def __init__(self):
        self._guard = threading.Lock()
        self._states: OrderedDict[str, _AuthorityState] = OrderedDict()

    @staticmethod
    def authority(url):
        parsed = urlsplit(url)
        return urlunsplit((parsed.scheme, parsed.netloc.casefold(), "", "", ""))

    def clear(self):
        with self._guard:
            self._states.clear()

    def _state(self, authority):
        with self._guard:
            if authority not in self._states:
                while len(self._states) >= MAX_CACHED_HOSTS:
                    removable = next((key for key, value in self._states.items()
                                      if value.references == 0 and (value.policy is None
                                      or not (value.policy.denied_reason or value.policy.unavailable_status)
                                      or value.expires <= time.monotonic())), None)
                    if removable is None:
                        raise SourcePermissionError("SOURCE_ROBOTS_CAPACITY")
                    del self._states[removable]
                self._states[authority] = _AuthorityState()
            state = self._states[authority]
            state.references += 1
            self._states.move_to_end(authority)
            return state

    def _release(self, state):
        with self._guard:
            state.references -= 1

    @staticmethod
    def _policy(response):
        status = response.status_code
        if status == 200:
            media_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().casefold()
            if media_type not in {"", "text/plain"}:
                return RobotsRules(denied_reason="SOURCE_ROBOTS_MALFORMED")
            return parse_robots(response.content)
        if status in {404, 410}:
            return RobotsRules()
        if status in {400, 401, 403}:
            return RobotsRules(unavailable_status=status)
        retry = max(FAILURE_TTL_SECONDS, retry_after_seconds(response.headers.get("Retry-After")) or 0)
        reason = "SOURCE_ROBOTS_RATE_LIMITED" if status == 429 else "SOURCE_ROBOTS_UNAVAILABLE"
        return RobotsRules(denied_reason=reason, retry_after_seconds=retry, status_code=status)

    def remember(self, origin_url, response, *, deadline=None):
        """A direct safe /robots.txt fetch seeds the same cache used by jobs."""
        authority = self.authority(origin_url)
        state = self._state(authority)
        acquired = False
        try:
            remaining = max(0.0, deadline-time.monotonic()) if deadline is not None else 10.0
            if not state.lock.acquire(timeout=remaining):
                raise httpx.ReadTimeout("Source policy cache deadline exceeded")
            acquired = True
            state.policy = self._policy(response)
            now = time.monotonic()
            state.last_request = now
            state.expires = now + (state.policy.retry_after_seconds if state.policy.denied_reason
                                   or state.policy.unavailable_status else POLICY_TTL_SECONDS)
        finally:
            if acquired:
                state.lock.release()
            self._release(state)

    def require(self, url, fetch_policy, *, deadline):
        authority = self.authority(url)
        state = self._state(authority)
        acquired = False
        try:
            remaining = deadline-time.monotonic()
            if remaining <= 0 or not state.lock.acquire(timeout=remaining):
                raise httpx.ConnectTimeout("Source policy deadline exceeded")
            acquired = True
            if state.policy is None or state.expires <= time.monotonic():
                try:
                    response = fetch_policy(authority+"/robots.txt")
                    state.policy = self._policy(response)
                except Exception:
                    state.policy = RobotsRules(denied_reason="SOURCE_ROBOTS_UNAVAILABLE")
                    state.expires = time.monotonic()+FAILURE_TTL_SECONDS
                    raise
                now = time.monotonic()
                state.last_request = now
                state.expires = now + (state.policy.retry_after_seconds if state.policy.denied_reason
                                       or state.policy.unavailable_status else POLICY_TTL_SECONDS)
            policy = state.policy
            if not policy.can_fetch(url):
                reason = policy.denied_reason or ("SOURCE_ROBOTS_UNAVAILABLE" if policy.unavailable_status
                                                   else "SOURCE_BLOCKED_ROBOTS")
                raise SourcePermissionError(reason, retry_after_seconds=policy.retry_after_seconds,
                                            status_code=policy.status_code or policy.unavailable_status)
            if policy.crawl_delay > MAX_CRAWL_DELAY:
                raise SourcePermissionError("SOURCE_CRAWL_DELAY_EXCEEDS_BUDGET",
                                            retry_after_seconds=policy.crawl_delay)
            wait = max(0.0, state.last_request+policy.crawl_delay-time.monotonic())
            if wait >= deadline-time.monotonic():
                raise httpx.ReadTimeout("Source crawl delay exceeds request deadline")
            if wait:
                time.sleep(wait)
            state.last_request = time.monotonic()
        finally:
            if acquired:
                state.lock.release()
            self._release(state)
