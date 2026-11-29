"""Offline evidence that a discovered ATS board belongs to the claimed employer.

A board answering its public API proves only that the board exists. Ownership
evidence here is narrower and checkable: the board was linked from a page on
the employer's own registrable domain (no cross-domain redirect), and the
board's token names the same employer. Anything weaker stays UNVERIFIED and
needs an operator's explicit approval. Nothing here fetches the network.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from urllib.parse import urlsplit

EMPLOYER_SITE_LINKED = "EMPLOYER_SITE_LINKED"
UNVERIFIED = "UNVERIFIED"
CONFLICT = "CONFLICT"
OPERATOR_APPROVED = "OPERATOR_APPROVED"
OPERATOR_CONFIGURED = "OPERATOR_CONFIGURED"
REJECTED = "REJECTED"
STATUSES = (EMPLOYER_SITE_LINKED, UNVERIFIED, CONFLICT, OPERATOR_APPROVED, OPERATOR_CONFIGURED, REJECTED)
# Statuses that count as independently verified ownership in coverage metrics.
VERIFIED_STATUSES = frozenset({EMPLOYER_SITE_LINKED, OPERATOR_APPROVED, OPERATOR_CONFIGURED})

_LEGAL_SUFFIXES = re.compile(
    r"\b(?:inc|incorporated|ltd|limited|llc|llp|corp|corporation|co|company|plc|gmbh|sa|ag|ulc|lp|"
    r"canada|group|holdings|technologies|technology|labs)\b\.?",
    re.I,
)
# Two-label public suffixes we encounter for Canadian and common employers.
_TWO_LABEL_SUFFIXES = frozenset({
    "co.uk", "org.uk", "ac.uk", "com.au", "co.jp", "co.in", "com.br", "gc.ca",
    "ab.ca", "bc.ca", "mb.ca", "nb.ca", "nl.ca", "ns.ca", "nt.ca", "nu.ca", "on.ca", "pe.ca", "qc.ca", "sk.ca", "yk.ca",
})
# Hosts that serve many employers: a link from here says nothing about ownership.
_SHARED_HOSTS = re.compile(
    r"(?:^|\.)(?:greenhouse\.io|lever\.co|ashbyhq\.com|smartrecruiters\.com|workable\.com|recruitee\.com|"
    r"personio\.(?:de|com)|teamtailor\.com|myworkdayjobs\.com|myworkdaysite\.com|icims\.com|"
    r"linkedin\.com|indeed\.(?:com|ca)|glassdoor\.(?:com|ca)|github\.io|github\.com|wordpress\.com|"
    r"blogspot\.com|medium\.com|notion\.site|wixsite\.com|squarespace\.com|webflow\.io|vercel\.app|netlify\.app)$",
    re.I,
)


def compact_name(name: str) -> str:
    text = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    text = _LEGAL_SUFFIXES.sub(" ", text.replace("&", " and "))
    return re.sub(r"[^a-z0-9]", "", text.casefold())


def registrable_domain(host: str) -> str:
    labels = [label for label in (host or "").casefold().rstrip(".").split(".") if label]
    if len(labels) >= 3 and ".".join(labels[-2:]) in _TWO_LABEL_SUFFIXES:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def _site_label(host: str) -> str:
    return registrable_domain(host).split(".", 1)[0]


def board_token(config) -> str | None:
    for attribute in ("board_token", "site", "job_board", "company_identifier"):
        value = getattr(config, attribute, None)
        if isinstance(value, str) and value.strip():
            return value
    url = getattr(config, "public_board_url", None) or getattr(config, "feed_url", None)
    if url:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        if getattr(config, "family", None) == "workable":
            slug = parsed.path.strip("/").split("/", 1)[0]
            return slug or None
        if getattr(config, "family", None) in {"jsonld", "rss"}:
            return _site_label(host) or None
        return host.split(".", 1)[0] or None
    return None


def _names_match(label: str, employer: str) -> bool:
    label = re.sub(r"[^a-z0-9]", "", label.casefold())
    if not label or not employer:
        return False
    if label == employer:
        return True
    shorter, longer = sorted((label, employer), key=len)
    # "shopify" ~ "shopifyinc" after suffix removal; never 2-3 letter fragments.
    return len(shorter) >= 5 and longer.startswith(shorter)


def _site_matches(label: str, employer: str) -> bool:
    """The domain may abbreviate the employer, never extend it ("shopify-careers.xyz")."""
    label = re.sub(r"[^a-z0-9]", "", label.casefold())
    return bool(label) and (label == employer or (len(label) >= 5 and employer.startswith(label)))


@dataclass(frozen=True)
class OwnershipEvidence:
    status: str
    reasons: tuple[str, ...]
    evidence: dict = field(default_factory=dict)

    def to_json(self) -> dict:
        return {"status": self.status, "reasons": list(self.reasons), **self.evidence}


def assess_ownership(*, company: str, config, linked_from: str | None, final_url: str | None = None,
                     existing_company: str | None = None) -> OwnershipEvidence:
    """Decide whether ``config`` is independently tied to ``company``.

    ``linked_from`` is the page where the board link was found; ``final_url``
    is where that page request ended after redirects.
    """
    employer = compact_name(company)
    token = board_token(config) or ""
    evidence = {"company": company, "board_token": token, "linked_from": linked_from}
    reasons: list[str] = []
    if existing_company is not None and compact_name(existing_company) != employer:
        return OwnershipEvidence(CONFLICT, ("IDENTITY_CLAIMED_BY_OTHER_EMPLOYER",),
                                 {**evidence, "existing_company": existing_company})
    if not linked_from:
        return OwnershipEvidence(UNVERIFIED, ("NO_EMPLOYER_PAGE",), evidence)
    try:
        page = urlsplit(linked_from)
        host = page.hostname or ""
    except ValueError:
        return OwnershipEvidence(UNVERIFIED, ("INVALID_PAGE_URL",), evidence)
    if page.scheme != "https" or not host:
        reasons.append("PAGE_NOT_HTTPS")
    if _SHARED_HOSTS.search(host):
        reasons.append("PAGE_ON_SHARED_HOST")
    if final_url:
        final_host = urlsplit(final_url).hostname or ""
        if registrable_domain(final_host) != registrable_domain(host):
            reasons.append("CROSS_DOMAIN_REDIRECT")
    if not _site_matches(_site_label(host), employer):
        reasons.append("SITE_DOMAIN_NOT_EMPLOYER")
    if not _names_match(token, employer):
        reasons.append("BOARD_TOKEN_NOT_EMPLOYER")
    evidence["site_domain"] = registrable_domain(host)
    if reasons:
        return OwnershipEvidence(UNVERIFIED, tuple(reasons), evidence)
    return OwnershipEvidence(EMPLOYER_SITE_LINKED, ("BOARD_LINKED_FROM_EMPLOYER_DOMAIN",), evidence)
