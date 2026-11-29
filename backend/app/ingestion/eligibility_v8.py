"""Current Canadian policy: v7 without the "term must be stated" review gate.

Owner decision (2026-11-27): an open internship, co-op or new-grad posting that does not
state its work term is published instead of waiting for manual review. A term stated
before 2027 is still excluded, and every other v7 gate is unchanged. v7 stays frozen.
"""

from __future__ import annotations

from dataclasses import replace

from backend.app.ingestion import eligibility_v7 as v7

POLICY_VERSION = "canada-early-career-2027-v8"
EligibilityStatus = v7.EligibilityStatus
EligibilityDecision = v7.EligibilityDecision
MINIMUM_TERM_YEAR = v7.MINIMUM_TERM_YEAR
NEEDS_VERIFICATION_REASONS = v7.NEEDS_VERIFICATION_REASONS
visible_evidence_text = v7.visible_evidence_text
interpret_title = v7.interpret_title
interpret_record = v7.interpret_record
normalize_locations = v7.normalize_locations
geography = v7.geography
extract_year_matches = v7.extract_year_matches
extract_term = v7.extract_term
graduate_only = v7.graduate_only
positive_undergraduate_evidence = v7.positive_undergraduate_evidence
status_for_reason = v7.status_for_reason
classify_job = v7.classify_job
scoped_records = v7.scoped_records
HELPDESK_OR_UNRELATED_IT_RE = v7.HELPDESK_OR_UNRELATED_IT_RE
EXTRA_CYBER_RE = v7.EXTRA_CYBER_RE
EXTRA_QA_RE = v7.EXTRA_QA_RE
GAMING_INDUSTRY_RE = v7.GAMING_INDUSTRY_RE
INTERN_COOP_TITLE_RE = v7.INTERN_COOP_TITLE_RE
NEW_GRAD_TITLE_RE = v7.NEW_GRAD_TITLE_RE
GRADUATE_ONLY_RE = v7.GRADUATE_ONLY_RE
CLOSED_TEXT_RE = v7.CLOSED_TEXT_RE
NON_WORK_DATE_CLAUSE_RE = v7.NON_WORK_DATE_CLAUSE_RE


def evaluate(record) -> EligibilityDecision:
    decision = v7.evaluate(record)
    if decision.reason == "TERM_REVIEW_REQUIRED":
        # No stated term is not a reason to hold an otherwise eligible open posting.
        decision = replace(decision, status=status_for_reason("accepted"), reason="accepted", term_verified=False)
    return replace(decision, policy_version=POLICY_VERSION)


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
