"""Current Canadian policy: technical internships, co-ops and new-grad roles from 2027.

Owner decision (2026-11-27): internships, co-ops and new-grad/entry-level roles are
all wanted, and a posting no longer needs explicit undergraduate wording. Every
other v6 gate is unchanged: visible official evidence, Canada, a 2027+ work
term, technical duties, and the exclusions (graduate-only, senior, gaming,
QA-only, help desk, cyber-only, non-technical). v6 stays immutable for history.
"""

from __future__ import annotations

import re
from dataclasses import replace

from backend.app.ingestion import eligibility_v6 as v6

POLICY_VERSION = "canada-early-career-2027-v7"
EligibilityStatus = v6.EligibilityStatus
EligibilityDecision = v6.EligibilityDecision
MINIMUM_TERM_YEAR = v6.MINIMUM_TERM_YEAR
NEEDS_VERIFICATION_REASONS = v6.NEEDS_VERIFICATION_REASONS
visible_evidence_text = v6.visible_evidence_text
interpret_title = v6.interpret_title
interpret_record = v6.interpret_record
normalize_locations = v6.normalize_locations
geography = v6.geography
extract_year_matches = v6.extract_year_matches
extract_term = v6.extract_term
graduate_only = v6.graduate_only
positive_undergraduate_evidence = v6.positive_undergraduate_evidence
status_for_reason = v6.status_for_reason
HELPDESK_OR_UNRELATED_IT_RE = v6.HELPDESK_OR_UNRELATED_IT_RE
EXTRA_CYBER_RE = v6.EXTRA_CYBER_RE
EXTRA_QA_RE = v6.EXTRA_QA_RE
GAMING_INDUSTRY_RE = v6.GAMING_INDUSTRY_RE
INTERN_COOP_TITLE_RE = v6.INTERN_COOP_TITLE_RE
GRADUATE_ONLY_RE = v6.GRADUATE_ONLY_RE
CLOSED_TEXT_RE = v6.CLOSED_TEXT_RE
NON_WORK_DATE_CLAUSE_RE = v6.NON_WORK_DATE_CLAUSE_RE

# New-grad / early-career titles that are now in scope as full-time roles.
NEW_GRAD_TITLE_RE = re.compile(
    r"\b(?:new[ -]?grad(?:uate)?s?|recent graduates?|university graduates?|graduate program|"
    r"graduate (?:software|developer|engineer)|early[ -]career|entry[ -]level|junior|jr\.?)\b",
    re.IGNORECASE,
)
_SENIOR_LEVELS = {"SENIOR", "STAFF", "PRINCIPAL", "LEAD"}


def _scope(record):
    base = v6._scope(record)
    if base.reason != "NOT_INTERNSHIP_OR_COOP" or not NEW_GRAD_TITLE_RE.search(record.title or ""):
        return base
    # A new-grad title: apply the gates v6 checks after the internship gate.
    reason = "accepted"
    if base.career_level in _SENIOR_LEVELS:
        reason = "SENIORITY_CONFLICT"
    elif not base.technical:
        reason = "TECHNICAL_RESPONSIBILITIES_UNVERIFIED"
    elif base.geography != "CA":
        reason = "CANADA_UNVERIFIED"
    return replace(base, accepted=reason == "accepted", career_level="ENTRY", reason=reason)


def evaluate(record) -> EligibilityDecision:
    """v6 gates with the new-grad scope and without the undergraduate-wording gate."""
    interpreted = interpret_record(record)
    base = _scope(interpreted)

    def decide(reason, term="UNKNOWN", verified=False):
        return EligibilityDecision(status_for_reason(reason), reason, term, verified, base.geography,
                                   base.employment_type, base.career_level, base.technical, POLICY_VERSION)

    source_status = (getattr(interpreted, "source_status", None) or "OPEN").upper()
    if source_status == "CLOSED" or v6._closed_by_text(interpreted):
        return decide("CLOSED_LISTING")
    if source_status == "UNAVAILABLE":
        return decide("SOURCE_UNAVAILABLE")
    if any(v6._NOT_OFFERED.search(getattr(interpreted, field, None) or "") for field in ("description", "evidence")):
        return decide("APPLICATION_OPEN_UNVERIFIED")
    if base.reason != "accepted":
        return decide(base.reason)
    clean_title = v6._strip_non_work_dates(interpreted.title) or ""
    term_evidence = v6._strip_non_work_dates(getattr(interpreted, "term_evidence", None))
    term_texts = tuple(v6._strip_non_work_dates(getattr(interpreted, field, None)) for field in ("evidence", "description", "duration"))
    if v6._work_term_conflict(clean_title, term_evidence, term_texts):
        return decide("WORK_TERM_CONFLICT")
    term, verified, before_target = v6._extract_clean_term(clean_title, term_evidence, term_texts)
    if not verified and not before_target and NEW_GRAD_TITLE_RE.search(clean_title):
        # New-grad titles state the start year bare ("New Grad 2027").
        years = [year for year, _ in extract_year_matches(clean_title, allow_bare_year=True)]
        if years and min(years) < MINIMUM_TERM_YEAR:
            before_target = True
        elif years:
            term, verified = str(min(years)), True
    if before_target:
        return decide("UNSUPPORTED_TERM_BEFORE_2027", term)
    if not verified:
        return decide("TERM_REVIEW_REQUIRED", term)
    return decide("accepted", term, True)


def classify_job(record):
    """Bounded Canada-only intake (see v6.classify_job), with the new-grad scope."""
    interpreted = interpret_record(record)
    base = _scope(interpreted)
    reviewable_technical = base.reason == "TECHNICAL_RESPONSIBILITIES_UNVERIFIED" and base.geography == "CA"
    return replace(base, accepted=base.accepted or reviewable_technical)


def scoped_records(records):
    retained = []
    for record in records:
        decision = classify_job(record)
        if decision.accepted:
            retained.append(record.model_copy(update={
                "employment_type": decision.employment_type,
                "hours_type": record.employment_type if record.employment_type in {"FULL_TIME", "PART_TIME"} else record.hours_type,
                "career_level": decision.career_level,
            }))
    return tuple(retained)


def publication_status(*, scope_eligible: bool | None, scope_reason: str | None,
                       scope_policy_version: str | None, lifecycle: str) -> str:
    if lifecycle == "CLOSED":
        return EligibilityStatus.CLOSED
    if scope_policy_version != POLICY_VERSION or scope_eligible is None:
        return EligibilityStatus.NEEDS_VERIFICATION
    if scope_eligible:
        return (EligibilityStatus.VERIFIED_ELIGIBLE_OPEN if lifecycle == "ACTIVE"
                else EligibilityStatus.SOURCE_UNAVAILABLE)
    if scope_reason == "accepted":
        return EligibilityStatus.NEEDS_VERIFICATION
    return status_for_reason(scope_reason or "REVERIFY_REQUIRED")

