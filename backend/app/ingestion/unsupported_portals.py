"""Recognize career portals the collectors cannot read, and record why (no network).

Recognizing a portal is not collecting it. Nothing here bypasses login,
CAPTCHA or JavaScript gates; it records the employer's official portal, the
provider, the missing capability and a realistic future integration route so
coverage gaps are explicit instead of silently dropped.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

MAX_HTML_CHARS = 256 * 1024
MAX_ANCHORS = 256

# (provider, host pattern, path pattern or None, reason, missing capability, suggested method)
_PORTALS: tuple[tuple[str, re.Pattern[str], re.Pattern[str] | None, str, str, str], ...] = (
    ("icims", re.compile(r"(?:^|\.)icims\.com$"), None,
     "iCIMS has no public listing API; only individual posting pages are public.",
     "PUBLIC_LISTING_API",
     "Keep per-posting JSON-LD verification; request the employer's XML/RSS job feed for listings."),
    ("taleo", re.compile(r"(?:^|\.)taleo\.net$"), None,
     "Taleo career sections render listings with JavaScript behind session state.",
     "PUBLIC_LISTING_API",
     "Ask the employer for a Taleo job feed or an authorized export; do not script the career section."),
    ("oracle_recruiting", re.compile(r"(?:^|\.)oraclecloud\.com$"), re.compile(r"/hcmUI/CandidateExperience", re.I),
     "Oracle Recruiting candidate sites use a tenant-specific, undocumented REST API.",
     "DOCUMENTED_PUBLIC_API",
     "Review tenant terms, then evaluate the public requisition search endpoint as a provisional adapter."),
    ("successfactors", re.compile(r"(?:^|\.)(?:successfactors\.(?:com|eu)|sapsf\.(?:com|eu)|jobs\.sap\.com)$"), None,
     "SuccessFactors career sites differ per tenant and rarely expose a stable public API.",
     "STABLE_TENANT_INTERFACE",
     "Use the employer's published XML job feed or sitemap when one exists."),
    ("dayforce", re.compile(r"(?:^|\.)dayforcehcm\.com$"), None,
     "Dayforce candidate portals are JavaScript applications without a documented public API.",
     "PUBLIC_LISTING_API",
     "Request an employer feed or authorized export."),
    ("government_portal", re.compile(
        r"(?:^|\.)(?:emploisfp-psjobs\.cfp-psc\.gc\.ca|jobs-emplois\.gc\.ca|gojobs\.gov\.on\.ca|"
        r"bcpublicservice\.gov\.bc\.ca|jobs\.alberta\.ca|carrieres\.gouv\.qc\.ca)$"), None,
     "Government recruiting portals require search sessions and have their own terms of use.",
     "AUTHORIZED_PUBLIC_FEED",
     "Use an official open-data or RSS feed published by the government; otherwise track manually."),
)


class _Anchors(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hrefs: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a" and len(self.hrefs) < MAX_ANCHORS:
            href = dict(attrs).get("href")
            if isinstance(href, str):
                self.hrefs.append(href)


def classify_portal(url: str) -> dict | None:
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = (parts.hostname or "").casefold()
    if parts.scheme != "https" or not host:
        return None
    for provider, host_re, path_re, reason, missing, method in _PORTALS:
        if host_re.search(host) and (path_re is None or path_re.search(parts.path)):
            # Keep only the portal entry point; never store query strings or session tokens.
            return {"provider": provider, "official_url": f"https://{host}{parts.path[:300]}",
                    "reason": reason, "missing_capability": missing, "suggested_method": method}
    return None


def find_unsupported_portal(page_url: str, html: str | None) -> dict | None:
    """The page itself, or the first unsupported portal it links to."""
    found = classify_portal(page_url)
    if found or not html:
        return found
    collector = _Anchors()
    collector.feed(html[:MAX_HTML_CHARS])
    for href in collector.hrefs:
        try:
            found = classify_portal(urljoin(page_url, href))
        except ValueError:
            continue
        if found:
            return {**found, "linked_from": page_url}
    return None
