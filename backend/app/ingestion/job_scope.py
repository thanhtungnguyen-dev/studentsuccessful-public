"""Current scope facade; frozen versions keep historical migrations reproducible.

Content decisions use the configured market policy. Runtime deadlines and
freshness remain separate from the immutable historical policy modules.
"""
from dataclasses import replace
from datetime import datetime, timezone

from backend.app.ingestion.deadlines_v1 import official_deadline
from backend.app.ingestion.market_policy import current_policy

_policy = current_policy()
POLICY_VERSION = _policy.POLICY_VERSION
# Versions whose accepted rows stay published (a newer policy only ever accepts more).
ACCEPTED_POLICY_VERSIONS = tuple(getattr(_policy, "ACCEPTED_VERSIONS", (POLICY_VERSION,)))
EligibilityStatus = _policy.EligibilityStatus
EligibilityDecision = _policy.EligibilityDecision
NEEDS_VERIFICATION_REASONS = _policy.NEEDS_VERIFICATION_REASONS | {"APPLICATION_DEADLINE_PASSED"}
classify_job = _policy.classify_job
geography = _policy.geography
scoped_records = _policy.scoped_records


def evaluate(record):
    result = current_policy().evaluate(record)
    deadline = official_deadline(record)
    if result.eligible and deadline is not None and deadline <= datetime.now(timezone.utc):
        return replace(result, status=EligibilityStatus.NEEDS_VERIFICATION, reason="APPLICATION_DEADLINE_PASSED")
    return result


def publication_status(**values):
    if values.get("scope_reason") == "APPLICATION_DEADLINE_PASSED" and values.get("lifecycle") != "CLOSED":
        return EligibilityStatus.NEEDS_VERIFICATION
    return current_policy().publication_status(**values)

__all__ = ["ACCEPTED_POLICY_VERSIONS", "POLICY_VERSION", "EligibilityStatus", "EligibilityDecision", "NEEDS_VERIFICATION_REASONS", "classify_job", "evaluate", "geography", "publication_status", "scoped_records"]
