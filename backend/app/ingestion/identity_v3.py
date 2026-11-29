"""Frozen V3 URL identity used by migration backfills and live callers.

Pure normalization only; callers validate destination trust and public fetching
separately. Unknown job routing parameters are deliberately retained.
"""
import hashlib
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_TRACKING_QUERY_KEYS = frozenset({"fbclid", "gclid", "mc_cid", "mc_eid"})

def canonical_url(value: str) -> str:
    """Hash a conservatively canonicalized HTTP URL for deterministic matching."""

    parsed = urlsplit(value)
    hostname = (parsed.hostname or "").casefold()
    if ":" in hostname:
        hostname = f"[{hostname}]"
    port = parsed.port
    if port is not None and (parsed.scheme.casefold(), port) not in {("http", 80), ("https", 443)}:
        hostname = f"{hostname}:{port}"
    pairs = [
        (key, item)
        for key, item in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.casefold().startswith("utm_") and key.casefold() not in _TRACKING_QUERY_KEYS
    ]
    path = parsed.path.rstrip("/")
    if parsed.username is not None or parsed.password is not None or parsed.scheme.casefold() not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Expected a credential-free HTTP(S) job URL")
    if hostname == "job-boards.greenhouse.io":
        hostname = "boards.greenhouse.io"
    if (
        hostname == "jobs.ashbyhq.com"
        and len(path.split("/")) == 4
        and path.endswith("/application")
    ):
        path = path[:-12]
    if (
        hostname in {"jobs.lever.co", "jobs.eu.lever.co"}
        and len(path.split("/")) == 4
        and path.endswith("/apply")
    ):
        path = path[:-6]
    if hostname == "apply.workable.com" and path.endswith("/apply"):
        path = path[:-6]
    if hostname.endswith(".workable.com") and path.endswith("/candidates/new"):
        path = path[:-15]
    if hostname.endswith(".recruitee.com") and path.startswith("/o/") and path.endswith("/c/new"):
        path = path[:-6]
    # Source/ref parameters are tracking only on known ATS hosts. Unknown
    # providers retain every routing/identity parameter except standard trackers.
    if hostname in {"boards.greenhouse.io", "jobs.lever.co", "jobs.eu.lever.co", "jobs.ashbyhq.com"}:
        pairs = [(key, item) for key, item in pairs if key.casefold() not in {"gh_src", "source", "lever-source", "lever-origin", "ref", "referrer"}]
    if hostname == "boards.greenhouse.io" and path.endswith("/apply"):
        path = path[:-6]
    canonical = urlunsplit(
        (
            parsed.scheme.casefold(),
            hostname,
            path,
            urlencode(sorted(pairs), doseq=True),
            "",
        )
    )
    return canonical



def canonical_url_fingerprint(value: str) -> str:
    return hashlib.sha256(canonical_url(value).encode("utf-8")).hexdigest()


class CanonicalIdentityConflict(ValueError):
    """Conflicting canonical/term evidence needs review, never a guessed merge."""
