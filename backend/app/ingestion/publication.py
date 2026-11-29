"""Runtime freshness rules, separate from immutable content-policy versions.

A failed source never closes a job. Its last official proof simply expires
from publication until a successful authorized observation refreshes it.
"""

from datetime import datetime, timedelta, timezone

from backend.app.core.config import settings


def verification_window():
    return timedelta(hours=settings.JOB_VERIFICATION_MAX_AGE_HOURS)


def official_proof_is_fresh(value, *, now=None):
    now = now or datetime.now(timezone.utc)
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return False
    if not isinstance(value, datetime) or value.tzinfo is None:
        return False
    return now - verification_window() < value <= now + timedelta(minutes=5)


def publication_status(*, scope_eligible, scope_reason, scope_policy_version,
                       lifecycle, scope_verified_at=None, scope_application_deadline_at=None, is_active=True, now=None):
    from backend.app.ingestion.job_scope import EligibilityStatus
    from backend.app.ingestion.job_scope import publication_status as content_status

    status = content_status(
        scope_eligible=scope_eligible, scope_reason=scope_reason,
        scope_policy_version=scope_policy_version, lifecycle=lifecycle)
    if status == EligibilityStatus.VERIFIED_ELIGIBLE_OPEN and (
        not is_active or not official_proof_is_fresh(scope_verified_at, now=now)
    ):
        return EligibilityStatus.SOURCE_UNAVAILABLE
    if status == EligibilityStatus.VERIFIED_ELIGIBLE_OPEN and scope_application_deadline_at is not None and scope_application_deadline_at <= (now or datetime.now(timezone.utc)):
        return EligibilityStatus.NEEDS_VERIFICATION
    return status
