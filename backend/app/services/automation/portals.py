"""Portal detection and site policy for employer application URLs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from backend.app.ingestion.identity import canonical_url  # noqa: F401

Portal = Literal["GREENHOUSE", "LEVER", "ASHBY", "GENERIC"]
SitePolicy = Literal["AUTOMATION_ALLOWED", "PREPARE_ONLY", "PROHIBITED"]

# Employer-hosted ATS application pages with first-party adapters.
PORTAL_DOMAINS: dict[str, Portal] = {
    "boards.greenhouse.io": "GREENHOUSE",
    "job-boards.greenhouse.io": "GREENHOUSE",
    "jobs.lever.co": "LEVER",
    "jobs.ashbyhq.com": "ASHBY",
}
# Sites whose terms prohibit application automation: never automated, even when
# allowlisted by mistake. Their listings may still link to an employer ATS page.
PROHIBITED_DOMAINS = (
    "linkedin.com",
    "indeed.com",
    "glassdoor.com",
    "ziprecruiter.com",
    "handshake.com",
    "joinhandshake.com",
)


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").casefold().rstrip(".")


def _matches(host: str, domain: str) -> bool:
    domain = domain.casefold().strip().lstrip(".")
    return bool(domain) and (host == domain or host.endswith("." + domain))


# One ATS serving the same boards under two hostnames. Greenhouse now redirects every
# boards.greenhouse.io job page to job-boards.greenhouse.io, so the two count as one origin.
ORIGIN_ALIASES = {"boards.greenhouse.io": "job-boards.greenhouse.io"}


def same_origin(left: str, right: str) -> bool:
    try:
        def origin(url):
            parts = urlsplit(url)
            if parts.scheme not in {"https", "http"} or not parts.hostname:
                return None
            host = parts.hostname.casefold().rstrip(".")
            if parts.scheme == "https":
                host = ORIGIN_ALIASES.get(host, host)
            return parts.scheme, host, parts.port or (443 if parts.scheme == "https" else 80)
        expected = origin(left)
        return expected is not None and expected == origin(right)
    except ValueError:
        return False




@dataclass(frozen=True)
class SiteDecision:
    portal: Portal
    policy: SitePolicy
    reason: str


def classify(url: str, allowlist: tuple[str, ...] | list[str]) -> SiteDecision:
    parts = urlsplit(url)
    host = _host(url)
    if parts.scheme not in {"https", "http"} or not host:
        return SiteDecision("GENERIC", "PREPARE_ONLY", "Not an http(s) application URL.")
    if any(_matches(host, domain) for domain in PROHIBITED_DOMAINS):
        return SiteDecision(
            "GENERIC", "PROHIBITED",
            "This site's terms do not permit automated applications. A complete packet is prepared for you to submit.",
        )
    portal: Portal = next((p for domain, p in PORTAL_DOMAINS.items() if _matches(host, domain)), "GENERIC")
    if parts.scheme != "https" and host not in {"127.0.0.1", "localhost"}:
        return SiteDecision(portal, "PREPARE_ONLY", "Only https application pages are automated.")
    if any(_matches(host, domain) for domain in allowlist):
        return SiteDecision(portal, "AUTOMATION_ALLOWED", "The site is on your automation allowlist.")
    # Any other careers site: the worker fills what it can; you finish and click Submit.
    return SiteDecision(portal, "AUTOMATION_ALLOWED", ASSISTED_ONLY_REASON)


ASSISTED_ONLY_REASON = "Your worker fills this form; you finish anything it cannot and click Submit yourself."


def assisted_only(url: str, allowlist: tuple[str, ...] | list[str]) -> bool:
    """Off the allowlist the worker never submits: approval opens the filled form for you."""
    host = _host(url)
    return not any(_matches(host, domain) for domain in allowlist)

