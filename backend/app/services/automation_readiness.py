"""One answer to "is my automation running?": each step's state and the action that fixes it.

Read-only. Every check comes from stored rows (no agent or runner is contacted):
resume, pending profile updates, auto-submit setting, local worker and reviewer heartbeats,
freshly verified jobs, and applications waiting for the owner's approval.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import and_, func, or_, select

from backend.app.core.config import settings
from backend.app.ingestion.publication import verification_window
from backend.app.models.automation import ApplicationAutomationJob, AutomationWorkerToken
from backend.app.models.job import JobLifecycle, NormalizedJob
from backend.app.models.profile_proposal import ProfileUpdateProposal
from backend.app.services import worker_idle
from backend.app.services.auto_preparation import primary_resume_version

WORKER_FRESH = timedelta(minutes=15)  # the worker polls at most every 5 minutes when idle
DISCOVERY_FRESH = timedelta(hours=30)  # one daily run, with slack


def _worker_seen(session, owner: UUID, capability: str) -> datetime | None:
    rows = session.execute(
        select(AutomationWorkerToken.id, AutomationWorkerToken.last_seen_at).where(
            AutomationWorkerToken.user_id == owner,
            AutomationWorkerToken.revoked_at.is_(None),
            AutomationWorkerToken.capabilities.contains([capability]),
        )
    ).all()
    # Heartbeats are kept in memory (no write per poll); merge them with the stored value.
    return max((value for token_id, stored in rows if (value := worker_idle.latest(stored, token_id))), default=None)


def readiness(owner: UUID, uow) -> dict:
    session = uow.session
    now = datetime.now(timezone.utc)

    has_resume = primary_resume_version(owner, session) is not None
    pending_updates = session.scalar(
        select(func.count(ProfileUpdateProposal.id)).where(
            ProfileUpdateProposal.user_id == owner, ProfileUpdateProposal.status == "PENDING")
    ) or 0
    published = and_(
        NormalizedJob.scope_eligible.is_(True), NormalizedJob.is_active.is_(True),
        NormalizedJob.lifecycle != JobLifecycle.CLOSED, NormalizedJob.scope_verified_at > now - verification_window(),
        or_(NormalizedJob.scope_application_deadline_at.is_(None), NormalizedJob.scope_application_deadline_at > now),
    )
    open_jobs, last_verified = session.execute(
        select(func.count(NormalizedJob.id).filter(published), func.max(NormalizedJob.scope_verified_at))).one()
    awaiting = session.scalar(
        select(func.count(ApplicationAutomationJob.id)).where(
            ApplicationAutomationJob.user_id == owner, ApplicationAutomationJob.status == "AWAITING_APPROVAL")
    ) or 0
    apply_seen = _worker_seen(session, owner, "APPLY")
    review_seen = _worker_seen(session, owner, "REVIEW")

    def fresh(seen: datetime | None, window: timedelta) -> bool:
        return seen is not None and seen > now - window

    checks = [
        {"key": "resume", "label": "Primary resume", "ok": has_resume,
         "detail": "Tailored resumes and cover letters start from it." if has_resume
         else "Upload your resume and set it as primary. Nothing can be prepared without it.",
         "action_href": None if has_resume else "/resumes"},
        {"key": "profile_updates", "label": "Profile updates", "ok": pending_updates == 0,
         "detail": "Nothing waiting." if pending_updates == 0 else f"{pending_updates} update(s) from your AI wait for you to accept.",
         "action_href": None if pending_updates == 0 else "/"},
        {"key": "jobs", "label": "Verified jobs", "ok": fresh(last_verified, DISCOVERY_FRESH) and open_jobs > 0,
         "detail": f"{open_jobs} open role(s) checked on the employer's page." if open_jobs
         else "No freshly verified roles yet. The daily run adds them at 11:45.",
         "action_href": "/jobs"},
        {"key": "apply_worker", "label": "Form-filling worker", "ok": fresh(apply_seen, WORKER_FRESH),
         "detail": "Running on your computer." if fresh(apply_seen, WORKER_FRESH)
         else "Not seen in the last 15 minutes. Is your computer on and signed in?",
         "action_href": None},
        {"key": "reviewer", "label": "Independent reviewer", "ok": fresh(review_seen, WORKER_FRESH),
         "detail": "Checks every filled form before you see it." if fresh(review_seen, WORKER_FRESH)
         else "Not seen in the last 15 minutes.",
         "action_href": None},
        {"key": "auto_submit", "label": "Submit on approval", "ok": bool(settings.AUTOMATION_AUTO_SUBMIT_ENABLED),
         "detail": "Approving sends the application." if settings.AUTOMATION_AUTO_SUBMIT_ENABLED
         else "Turned off on the server: approving will not send yet.",
         "action_href": None},
    ]
    return {
        "ready": all(check["ok"] for check in checks),
        "awaiting_approval": awaiting,
        "checks": checks,
        "checked_at": now,
    }
