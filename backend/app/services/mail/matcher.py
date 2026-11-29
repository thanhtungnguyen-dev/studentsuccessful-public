"""Link a recruiting email to one of the user's applications, or send it to review.

Hierarchy (strongest first):

1. ``RECEIPT``  — a confirmation/receipt id recorded at submission appears in the email;
2. ``THREAD``   — an earlier message of the same thread was linked by the user;
3. ``COMPANY_ROLE`` — the company matches and the role title appears in the email;
4. ``COMPANY``  — the company matches exactly one application.

Several applications at the same company with no distinguishing role go to
review with the candidates listed.  An email older than the application is
never matched to it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

_SUFFIXES = re.compile(r"\b(inc|incorporated|llc|ltd|limited|corp|corporation|co|company|gmbh|plc|technologies|technology|labs|group)\b\.?")
_TOKEN = re.compile(r"[a-z0-9]+")
_GENERIC_DOMAINS = {
    "gmail", "outlook", "yahoo", "hotmail", "greenhouse", "lever", "ashbyhq", "myworkday", "workday", "icims",
    "smartrecruiters", "workable", "jobvite", "mail", "notifications", "noreply", "no", "reply", "talent", "careers", "hire",
}


@dataclass(frozen=True)
class ApplicationRef:
    id: str
    company: str
    title: str
    applied_at: datetime | None
    receipt_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class MatchResult:
    application_id: str | None
    method: str  # RECEIPT | THREAD | COMPANY_ROLE | COMPANY | AMBIGUOUS | NONE
    confidence: float
    candidates: tuple[str, ...] = field(default_factory=tuple)
    reason: str = ""


def normalize_company(name: str) -> str:
    return " ".join(_TOKEN.findall(_SUFFIXES.sub(" ", name.casefold())))


def _contains_phrase(haystack: str, phrase: str) -> bool:
    return bool(phrase) and re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", haystack) is not None


def _title_in_text(title: str, text: str) -> bool:
    words = [w for w in _TOKEN.findall(title.casefold()) if w not in {"intern", "internship", "co", "op", "coop", "the", "and", "of", "summer", "fall", "winter", "spring"} and not w.isdigit()]
    if not words:
        return False
    return _contains_phrase(text, " ".join(_TOKEN.findall(title.casefold()))) or (
        len(words) >= 2 and all(_contains_phrase(text, w) for w in words)
    )


def match(
    *,
    subject: str,
    snippet: str,
    sender: str,
    received_at: datetime,
    applications: list[ApplicationRef],
    thread_application_id: str | None,
) -> MatchResult:
    # Normalized like company names, so legal suffixes never block a match.
    text = normalize_company(f"{subject} {snippet}")
    raw = f"{subject}\n{snippet}"
    eligible = [a for a in applications if a.applied_at is None or received_at >= a.applied_at - timedelta(days=1)]

    receipt_matches = [a for a in eligible if any(
        len(r) >= 5 and re.search(r"(?<![a-z0-9])" + re.escape(r) + r"(?![a-z0-9])", raw, re.I)
        for r in a.receipt_ids
    )]
    if len(receipt_matches) > 1 or (receipt_matches and thread_application_id and receipt_matches[0].id != thread_application_id):
        return MatchResult(None, "AMBIGUOUS", 0.0, tuple(a.id for a in receipt_matches), "Receipt or thread identities conflict. Choose the application.")
    if receipt_matches:
        application = receipt_matches[0]
        return MatchResult(application.id, "RECEIPT", 0.98, (application.id,), "Exact recorded receipt number.")
    if thread_application_id and any(a.id == thread_application_id for a in eligible):
        return MatchResult(thread_application_id, "THREAD", 0.95, (thread_application_id,), "Same mailbox thread as a message you linked.")

    sender_name = normalize_company(sender.split("<")[0])
    domain_labels = set(_TOKEN.findall(sender.split("@")[-1].casefold())) - _GENERIC_DOMAINS - {"com", "ca", "io", "co", "org", "net", "ai", "us"}
    by_company = []
    for application in eligible:
        company = normalize_company(application.company)
        if not company:
            continue
        compact = company.replace(" ", "")
        if _contains_phrase(text, company) or _contains_phrase(sender_name, company) or compact in domain_labels:
            by_company.append(application)
    if not by_company:
        return MatchResult(None, "NONE", 0.0, (), "No application matches the company in this email.")
    with_title = [a for a in by_company if _title_in_text(a.title, text)]
    if len(with_title) == 1:
        return MatchResult(with_title[0].id, "COMPANY_ROLE", 0.9, tuple(a.id for a in by_company), "Company and role title both appear in the email.")
    if len(by_company) == 1:
        return MatchResult(None, "COMPANY", 0.3, (by_company[0].id,), "Company only: choose the role before applying this update.")
    return MatchResult(
        None, "AMBIGUOUS", 0.3, tuple(a.id for a in by_company),
        "Several of your applications are at this company and the email does not say which role. Choose one.",
    )
