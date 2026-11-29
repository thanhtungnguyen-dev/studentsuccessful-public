"""One undergraduate Canada 2027+ eligibility policy for every publication path.

Local discovery (``local_automation.scope``), PostgreSQL canonical resolution,
the legacy-row migration and every public read share this module, so the same
evidence always produces the same decision. Migration a7c3e9f1d2b5 imports it, so
keep its behaviour frozen: a future policy change belongs in a new versioned module. ``scope_v3`` stays frozen because a
historical migration imports it; this policy builds on it and only narrows it.

A job is content-eligible only with explicit evidence of all four conditions:
Canadian location (or Canada-eligible remote), a genuine internship/co-op, a
relevant technical role, and a work term in 2027 or later. Whether it is still
open is lifecycle evidence, kept separate: see ``publication_status``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from types import SimpleNamespace

from backend.app.ingestion.scope_v3 import classify_job

POLICY_VERSION = "canada-undergrad-2027-v4"
MINIMUM_TERM_YEAR = 2027


class EligibilityStatus:
    VERIFIED_ELIGIBLE_OPEN = "VERIFIED_ELIGIBLE_OPEN"
    NEEDS_VERIFICATION = "NEEDS_VERIFICATION"
    VERIFIED_INELIGIBLE = "VERIFIED_INELIGIBLE"
    CLOSED = "CLOSED"
    SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"

    ALL = (VERIFIED_ELIGIBLE_OPEN, NEEDS_VERIFICATION, VERIFIED_INELIGIBLE, CLOSED, SOURCE_UNAVAILABLE)


# Reasons that mean "evidence is missing", never "evidence says no".
NEEDS_VERIFICATION_REASONS = frozenset(
    {"CANADA_UNVERIFIED", "TERM_REVIEW_REQUIRED", "REVERIFY_REQUIRED", "SOURCE_UNAVAILABLE"}
)

HELPDESK_OR_UNRELATED_IT_RE = re.compile(
    r"\b(?:help[ -]?desk|service[ -]?desk|it support|desktop support|"
    r"tech(?:nical)? support(?: specialist| analyst| intern| co[ -]?op)?|"
    r"it (?:technician|specialist|intern|co[ -]?op|administrator)|"
    r"systems? administrator|sysadmin|network administrator)\b",
    re.IGNORECASE,
)
EXTRA_CYBER_RE = re.compile(
    r"\b(?:infosec|security operations|threat intelligence|vulnerability (?:analyst|researcher)|"
    r"identity and access management|iam (?:engineer|intern|co[ -]?op)|red team|blue team)\b",
    re.IGNORECASE,
)
EXTRA_QA_RE = re.compile(
    r"\b(?:qa (?:intern|co[ -]?op|analyst|specialist)|testing (?:intern|co[ -]?op)|"
    r"test analyst|manual tester|verification and validation (?:engineer|intern))\b",
    re.IGNORECASE,
)
GAMING_INDUSTRY_RE = re.compile(
    r"\b(?:game development|gaming industry|gaming-industry|game studio|video game(?:s)?|"
    r"game engine|gameplay|unreal engine gameplay|unity game)\b",
    re.IGNORECASE,
)
NEW_GRAD_TITLE_RE = re.compile(
    r"\b(?:new[ -]?grad(?:uate)?|university graduate|graduate program)\b", re.IGNORECASE
)
INTERN_COOP_TITLE_RE = re.compile(r"\b(?:intern(?:ship)?|co[ -]?op|cooperative education)\b", re.I)
GRADUATE_ONLY_RE = re.compile(
    r"\b(?:ph\.?d\.?|doctoral|master'?s|masters|graduate[- ]level)\b"
    r"[^.\n;]{0,45}\b(?:only|required|mandatory|minimum|must)\b|"
    r"\b(?:only|must|requires?|minimum)\b[^.\n;]{0,45}"
    r"\b(?:ph\.?d\.?|doctoral|master'?s|masters|graduate[- ]level)\b",
    re.IGNORECASE,
)
CLOSED_TEXT_RE = re.compile(
    r"\b(?:no longer accepting applications|position has been filled|requisition closed|"
    r"posting is closed|applications are closed)\b",
    re.IGNORECASE,
)

_MONTH = (
    r"Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t|tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?"
)
_SEASON_YEAR_RE = re.compile(
    r"\b(?P<season>(?:Winter|Spring|Summer|Fall|Autumn)(?:\s*(?:/|,|&|and|or|-)\s*"
    r"(?:Winter|Spring|Summer|Fall|Autumn))*)\s*[-/]?\s*(?P<year>20\d{2})\b",
    re.IGNORECASE,
)
_YEAR_SEASON_RE = re.compile(
    r"\b(?P<year>20\d{2})\s*[-/]?\s*(?P<season>Winter|Spring|Summer|Fall|Autumn)\b", re.IGNORECASE
)
_QUARTER_YEAR_RE = re.compile(r"\b(?P<quarter>Q[1-4])\s*[-/]?\s*(?P<year>20\d{2})\b", re.I)
_MONTH_RANGE_YEAR_RE = re.compile(
    rf"\b(?P<start_month>{_MONTH})\s*(?:-|to|–|—)\s*(?P<end_month>{_MONTH})\s+(?P<year>20\d{{2}})\b",
    re.IGNORECASE,
)
_MONTH_YEAR_RE = re.compile(rf"\b(?P<month>{_MONTH})\s+(?P<year>20\d{{2}})\b", re.IGNORECASE)
_TERM_YEAR_CONTEXT_RE = re.compile(
    r"(?:\b(?:for|starting|start(?:s|ing)?(?:\s+in)?|term|cohort|co[ -]?op|intern(?:ship)?|work term)\b"
    r"[^.\n;]{0,25})\b(?P<year>20\d{2})\b",
    re.IGNORECASE,
)
_BARE_YEAR_RE = re.compile(r"\b(20\d{2})\b")
# Application deadlines, posting dates and graduation years are not work terms.
NON_WORK_DATE_CLAUSE_RE = re.compile(
    r"\b(?:application(?:s)?|apply by|application deadline|closing date|due date|"
    r"posted|published|graduat(?:e|ing|ion)|class of|degree completion)\b",
    re.IGNORECASE,
)
_GRADUATE = r"(?:ph\.?d\.?|doctoral|master['’]?s|masters|graduate[- ]level)"
_UNDERGRADUATE = r"(?:bachelor['’]?s?|undergraduate)"
_DEGREE_ALTERNATIVES_RE = re.compile(
    _UNDERGRADUATE + r"[^;\n.]{0,80}\bor\b[^;\n]{0,80}" + _GRADUATE
    + "|" + _GRADUATE + r"[^;\n]{0,80}\bor\b[^;\n.]{0,80}" + _UNDERGRADUATE,
    re.I,
)


_DASH_COUNTRY_RE = re.compile(r"\s+[-–—]\s+(canada|usa|us|united states)\s*$", re.I)
# Explicit countries/regions that are not Canada. Only used to classify a
# location as outside Canada, never to accept one.
_OUTSIDE_TOKENS = frozenset({
    "nz", "new zealand", "gb", "uk", "united kingdom", "england", "scotland", "wales", "ireland",
    "mexico", "philippines", "indonesia", "india", "germany", "netherlands", "italy", "france", "spain",
    "poland", "portugal", "brazil", "argentina", "colombia", "japan", "china", "singapore", "australia",
    "emea", "apac", "latam", "worldwide",
})


def normalize_locations(locations) -> tuple[str, ...]:
    """Split multi-location strings and turn "City, Province - Canada" into "City, Province, Canada"."""
    result = []
    for raw in locations or ():
        for chunk in re.split(r"[;|\n]", raw or ""):
            chunk = " ".join(chunk.split())
            if chunk:
                result.append(_DASH_COUNTRY_RE.sub(lambda m: ", " + m.group(1), chunk))
    return tuple(result)


def _explicitly_outside(location: str) -> bool:
    text = location.casefold()
    tokens = {part.strip(" .()") for part in re.split(r"[,\-–—]", text)}
    return bool(tokens & _OUTSIDE_TOKENS) and "canada" not in text


def extract_year_matches(text: str, *, allow_bare_year: bool = False) -> list[tuple[int, str]]:
    matches: list[tuple[int, str]] = []
    for match in _SEASON_YEAR_RE.finditer(text):
        year = int(match.group("year"))
        matches.append((year, f"{' '.join(match.group('season').title().split())} {year}"))
    for match in _YEAR_SEASON_RE.finditer(text):
        year = int(match.group("year"))
        matches.append((year, f"{match.group('season').title()} {year}"))
    for match in _QUARTER_YEAR_RE.finditer(text):
        year = int(match.group("year"))
        matches.append((year, f"{match.group('quarter').upper()} {year}"))
    if not matches:
        for match in _MONTH_RANGE_YEAR_RE.finditer(text):
            year = int(match.group("year"))
            matches.append((year, f"{match.group('start_month').title()} - {match.group('end_month').title()} {year}"))
    if not matches:
        for match in _MONTH_YEAR_RE.finditer(text):
            year = int(match.group("year"))
            matches.append((year, f"{match.group('month').title()} {year}"))
    if not matches:
        for match in _TERM_YEAR_CONTEXT_RE.finditer(text):
            year = int(match.group("year"))
            matches.append((year, str(year)))
    if allow_bare_year and not matches:
        matches.extend((int(match.group(1)), match.group(1)) for match in _BARE_YEAR_RE.finditer(text))
    return matches


def _description_term_matches(text: str) -> list[tuple[int, str]]:
    result: list[tuple[int, str]] = []
    for clause in re.split(r"[.;\n]+", text):
        if clause.strip() and not NON_WORK_DATE_CLAUSE_RE.search(clause):
            result.extend(extract_year_matches(clause))
    return result


def extract_term(
    title: str, term_evidence: str | None = None, texts: tuple[str | None, ...] = ()
) -> tuple[str, bool, bool]:
    """Return ``(term, term_verified, explicitly_before_2027)`` from work-term evidence only."""
    matches: list[tuple[int, str]] = []
    if term_evidence and not NON_WORK_DATE_CLAUSE_RE.search(term_evidence):
        matches.extend(extract_year_matches(term_evidence, allow_bare_year=True))
    if not NON_WORK_DATE_CLAUSE_RE.search(title):
        matches.extend(extract_year_matches(title))
    if not matches:
        for text in texts:
            if text:
                matches.extend(_description_term_matches(text))
    if not matches:
        return "UNKNOWN", False, False
    eligible = [(year, label) for year, label in matches if year >= MINIMUM_TERM_YEAR]
    if eligible:
        seasonal = [label for _, label in eligible if not label.isdigit()]
        return (seasonal[0] if seasonal else eligible[0][1]), True, False
    return matches[0][1], False, True


def graduate_only(title: str, texts: tuple[str | None, ...] = ()) -> bool:
    """A degree alternative that includes undergraduates is not graduate-only."""
    if (
        re.search(_GRADUATE, title, re.I)
        and not re.search(_UNDERGRADUATE, title, re.I)
        and not re.search(r"\b(?:preferred|optional)\b", title, re.I)
    ):
        return True
    for text in texts:
        for clause in re.split(r"[;\n]+", text or ""):
            if GRADUATE_ONLY_RE.search(clause) and not _DEGREE_ALTERNATIVES_RE.search(clause):
                return True
    return False


def _exclusion(title: str, role: str, evidence: str, texts: tuple[str | None, ...]) -> str | None:
    if graduate_only(title, texts):
        return "GRADUATE_ONLY"
    if HELPDESK_OR_UNRELATED_IT_RE.search(title):
        return "HELPDESK_OR_UNRELATED_IT"
    if EXTRA_CYBER_RE.search(title):
        return "CYBER_SPECIALIST"
    if EXTRA_QA_RE.search(title):
        return "QA_ONLY_SPECIALIST"
    if GAMING_INDUSTRY_RE.search(f"{title} | {role}") or (
        re.search(r"\b(?:vr|ar|xr|virtual reality|augmented reality)\b", title, re.I)
        and GAMING_INDUSTRY_RE.search(evidence)
    ) or re.search(r"\bgaming[- ]industry\b|\bgame development\b", evidence, re.I):
        return "GAME_SPECIALIST"
    if NEW_GRAD_TITLE_RE.search(title) and not INTERN_COOP_TITLE_RE.search(title):
        return "NOT_INTERNSHIP_OR_COOP"
    return None


def status_for_reason(reason: str) -> str:
    if reason == "accepted":
        return EligibilityStatus.VERIFIED_ELIGIBLE_OPEN
    if reason == "CLOSED_LISTING":
        return EligibilityStatus.CLOSED
    if reason == "SOURCE_UNAVAILABLE":
        return EligibilityStatus.SOURCE_UNAVAILABLE
    if reason in NEEDS_VERIFICATION_REASONS:
        return EligibilityStatus.NEEDS_VERIFICATION
    return EligibilityStatus.VERIFIED_INELIGIBLE


@dataclass(frozen=True)
class EligibilityDecision:
    status: str
    reason: str
    term: str
    term_verified: bool
    geography: str
    employment_type: str
    career_level: str
    technical: bool
    policy_version: str = POLICY_VERSION

    @property
    def eligible(self) -> bool:
        """Content-eligible: all four conditions confirmed. Not proof the job is open."""
        return self.status == EligibilityStatus.VERIFIED_ELIGIBLE_OPEN


def evaluate(record) -> EligibilityDecision:
    """Evaluate one record.

    Required attributes: ``title``, ``locations``. Optional: ``role``,
    ``description``, ``evidence``, ``term_evidence``, ``duration``,
    ``employment_type``, ``career_level``, ``source_status`` (OPEN, CLOSED or
    UNAVAILABLE). Missing evidence yields NEEDS_VERIFICATION, never eligibility.
    """
    title = record.title or ""
    role = getattr(record, "role", None) or "Unspecified"
    description = getattr(record, "description", None)
    evidence = getattr(record, "evidence", None)
    term_evidence = getattr(record, "term_evidence", None)
    duration = getattr(record, "duration", None)
    texts = (description, evidence)
    locations = normalize_locations(record.locations)
    base = classify_job(SimpleNamespace(
        title=title, role=role, locations=locations,
        employment_type=getattr(record, "employment_type", None) or "UNSPECIFIED",
        career_level=getattr(record, "career_level", None) or "UNSPECIFIED",
        description="\n".join(text for text in texts if text) or None,
    ))

    def decide(reason: str, term: str = "UNKNOWN", verified: bool = False) -> EligibilityDecision:
        return EligibilityDecision(
            status_for_reason(reason), reason, term, verified, base.geography,
            base.employment_type, base.career_level, base.technical,
        )

    source_status = (getattr(record, "source_status", None) or "OPEN").upper()
    if source_status == "CLOSED" or CLOSED_TEXT_RE.search(f"{title}\n{evidence or ''}"):
        return decide("CLOSED_LISTING")
    if source_status == "UNAVAILABLE":
        return decide("SOURCE_UNAVAILABLE")
    reason = _exclusion(title, role, evidence or "", texts) or base.reason
    if reason == "CANADA_UNVERIFIED" and locations and all(_explicitly_outside(loc) for loc in locations):
        reason = "OUTSIDE_CANADA"
    if reason != "accepted":
        return decide(reason)
    term, verified, before_target = extract_term(title, term_evidence, (evidence, description, duration))
    if before_target:
        return decide("UNSUPPORTED_TERM_BEFORE_2027", term)
    if not verified:
        return decide("TERM_REVIEW_REQUIRED", term)
    return decide("accepted", term, True)


def publication_status(*, scope_eligible: bool | None, scope_reason: str | None,
                       scope_policy_version: str | None, lifecycle: str) -> str:
    """Explicit mapping from stored canonical columns to the five public states."""
    if lifecycle == "CLOSED":
        return EligibilityStatus.CLOSED
    if scope_policy_version != POLICY_VERSION or scope_eligible is None:
        return EligibilityStatus.NEEDS_VERIFICATION
    if scope_eligible:
        return (EligibilityStatus.VERIFIED_ELIGIBLE_OPEN if lifecycle == "ACTIVE"
                else EligibilityStatus.SOURCE_UNAVAILABLE)
    return status_for_reason(scope_reason or "REVERIFY_REQUIRED")

