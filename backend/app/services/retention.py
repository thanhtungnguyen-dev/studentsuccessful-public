"""Reference-aware retention. Preview by default; final documents are never TTL data."""
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import delete, exists, or_, select

from backend.app.core.storage import get_storage_adapter
from backend.app.models.application import Application
from backend.app.models.automation import ApplicationAttempt, ApplicationAutomationJob
from backend.app.models.base import utc_now
from backend.app.models.job import JobSourceObservation, NormalizedJob, RawJobSnapshot, UserJobState
from backend.app.models.platform import CleanupDeletion, LocalPreparationTask
from backend.app.models.user import User

_TERMINAL = {"SUBMITTED_CONFIRMED", "SKIPPED"}


def protected_job(session, job_id, owner):
    return bool(session.scalar(select(exists().where(
        ApplicationAutomationJob.job_id == job_id, ApplicationAutomationJob.status.not_in(_TERMINAL)
    )))) or bool(session.scalar(select(exists().where(
        LocalPreparationTask.job_id == job_id, LocalPreparationTask.status.in_(("PENDING", "CLAIMED"))
    )))) or bool(session.scalar(select(exists().where(
        UserJobState.canonical_job_id == job_id, UserJobState.saved.is_(True), UserJobState.user_id != owner
    )))) or bool(session.scalar(select(exists().where(
        Application.job_id == job_id, Application.requirements_snapshot.is_(None), Application.tailored_revision_id.is_(None)
    ))))


class RetentionService:
    @staticmethod
    def preview(owner, uow, *, now=None, limit=50):
        now = now or utc_now()
        limit = max(1, min(limit, 100))
        session = uow.session
        jobs = []
        for application in session.scalars(select(Application).where(Application.user_id == owner,
            Application.applied_at <= now - timedelta(hours=48)).order_by(Application.applied_at, Application.id).limit(limit)):
            if application.job_id in jobs or protected_job(session, application.job_id, owner):
                continue
            jobs.append(application.job_id)
        screenshots = []
        for attempt in session.scalars(select(ApplicationAttempt).join(ApplicationAutomationJob,
            ApplicationAutomationJob.id == ApplicationAttempt.automation_job_id).where(ApplicationAutomationJob.user_id == owner,
            ApplicationAutomationJob.status.in_(_TERMINAL), ApplicationAttempt.finished_at <= now - timedelta(hours=24))
            .order_by(ApplicationAttempt.finished_at, ApplicationAttempt.id).limit(limit)):
            if (attempt.confirmation or {}).get("retain_screenshot"):
                continue
            screenshots.extend(attempt.screenshot_keys)
        return dict(job_ids=[str(value) for value in jobs], temporary_screenshot_objects=len(screenshots),
                    final_documents="PROTECTED", physical_bytes_reclaimed=None, dry_run=True)

    @classmethod
    def run(cls, owner, uow, *, apply=False, now=None, storage=None, limit=50):
        now = now or utc_now()
        plan = cls.preview(owner, uow, now=now, limit=limit)
        if not apply:
            return plan
        session = uow.session
        # Same lock order as queue/permit. Never delete work from its owner while
        # another request reserves it. Other-owner references are rechecked too.
        session.scalar(select(User.id).where(User.id == owner).with_for_update())
        purged = []
        for job_id in plan["job_ids"]:
            job = session.scalar(select(NormalizedJob).where(NormalizedJob.id == job_id).with_for_update())
            if job is None or protected_job(session, job.id, owner):
                continue
            source_ids = select(JobSourceObservation.job_source_record_id).where(JobSourceObservation.canonical_job_id == job.id)
            session.execute(delete(RawJobSnapshot).where(or_(RawJobSnapshot.job_source_record_id == job.job_source_record_id,
                                                              RawJobSnapshot.job_source_record_id.in_(source_ids))))
            job.description = None
            for observation in session.scalars(select(JobSourceObservation).where(JobSourceObservation.canonical_job_id == job.id)):
                observation.description = None
                if observation.fact_projection and "description" in observation.fact_projection:
                    observation.fact_projection = {**observation.fact_projection, "description": None}
            purged.append(str(job.id))
        for attempt in session.scalars(select(ApplicationAttempt).join(ApplicationAutomationJob,
            ApplicationAutomationJob.id == ApplicationAttempt.automation_job_id).where(ApplicationAutomationJob.user_id == owner,
            ApplicationAutomationJob.status.in_(_TERMINAL), ApplicationAttempt.finished_at <= now - timedelta(hours=24))
            .order_by(ApplicationAttempt.finished_at, ApplicationAttempt.id).limit(max(1, min(limit, 100))).with_for_update(of=ApplicationAttempt)):
            if (attempt.confirmation or {}).get("retain_screenshot"):
                continue
            for key in attempt.screenshot_keys:
                old = session.scalar(select(CleanupDeletion.id).where(CleanupDeletion.user_id == owner, CleanupDeletion.storage_key == key))
                if old is None:
                    session.add(CleanupDeletion(user_id=owner, storage_key=key))
            attempt.screenshot_keys = []
        uow.commit()
        # Filesystem/object-store I/O is outside SQL transactions. A durable row
        # survives crashes and provider failures; delete markers are not physical
        # reclamation measurements.
        storage = storage or get_storage_adapter()
        removed, failed = 0, 0
        rows = list(session.scalars(select(CleanupDeletion).where(CleanupDeletion.user_id == owner,
            CleanupDeletion.state != "DELETED", CleanupDeletion.attempts < 5,
            or_(CleanupDeletion.retry_after.is_(None), CleanupDeletion.retry_after <= now))
            .order_by(CleanupDeletion.created_at, CleanupDeletion.id).limit(max(1, min(limit, 100)))))
        for row in rows:
            identity = row.id
            uow.commit()
            current = session.scalar(select(CleanupDeletion).where(CleanupDeletion.id == identity).with_for_update(skip_locked=True))
            if current is None or current.state == "DELETED" or (current.lease_expires_at and current.lease_expires_at > now):
                uow.commit()
                continue
            token, key = uuid4(), current.storage_key
            current.lease_token = token
            current.lease_expires_at = now + timedelta(minutes=5)
            uow.commit()
            error = None
            try:
                storage.delete(key)
            except Exception as exc:
                error = type(exc).__name__[:100]
            current = session.scalar(select(CleanupDeletion).where(CleanupDeletion.id == identity).with_for_update())
            if current.lease_token != token:
                uow.commit()
                continue
            current.lease_token = None
            current.lease_expires_at = None
            current.attempts += 1
            current.state = "FAILED" if error else "DELETED"
            current.last_error = error
            current.retry_after = now + timedelta(minutes=min(60, 2 ** current.attempts)) if error else None
            failed += bool(error)
            removed += not bool(error)
            uow.commit()
        return {**plan, "dry_run": False, "job_ids": purged, "logical_objects_deleted": removed, "failed_objects": failed}
