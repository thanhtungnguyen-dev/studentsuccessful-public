"""Owner-scoped platform controls. These endpoints never activate integrations."""
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response

from backend.app.api.deps import get_current_user, get_uow, require_csrf
from backend.app.core.exceptions import StudentSuccessfulException
from backend.app.schemas.platform import (
    CampusImportInput,
    CandidateBatchInput,
    CandidateBatchRead,
    PlatformReadiness,
    PlatformSettingsRead,
    PlatformSettingsUpdate,
    PreparationCompletion,
    PreparationInput,
    PreparationRead,
    QualityReviewInput,
    ReadinessReviewInput,
)
from backend.app.services.application_automation import ApplicationAutomationService
from backend.app.services.automation import readiness as policy
from backend.app.services.campus_import import CampusImportService
from backend.app.services.discovery_intake import DiscoveryIntakeService
from backend.app.services.platform import PlatformService
from backend.app.services.preparation import PreparationService

router = APIRouter(prefix="/platform", tags=["platform"])


@router.get("/readiness", response_model=PlatformReadiness)
def readiness(user=Depends(get_current_user), uow=Depends(get_uow)):
    return PlatformService.readiness(user.id, uow.session)


@router.patch("/settings", response_model=PlatformSettingsRead)
def settings(payload: PlatformSettingsUpdate, auth=Depends(require_csrf), uow=Depends(get_uow)):
    return PlatformService.update(auth[0].id, payload, uow)


@router.post("/discovery/batches", response_model=CandidateBatchRead)
def intake(payload: CandidateBatchInput, auth=Depends(require_csrf), uow=Depends(get_uow)):
    return DiscoveryIntakeService.ingest(auth[0].id, payload, uow)


@router.post("/campus/imports", response_model=CandidateBatchRead)
def campus_import(payload: CampusImportInput, auth=Depends(require_csrf), uow=Depends(get_uow)):
    """Import the current student's local export without accessing Elevate sessions."""
    return CampusImportService.ingest(auth[0].id, payload, uow)


@router.get("/campus/imports")
def campus_imports(limit: int = Query(100, ge=1, le=100),
                   offset: int = Query(0, ge=0, le=10000),
                   user=Depends(get_current_user), uow=Depends(get_uow)):
    return {"items": CampusImportService.list_private(
        user.id, uow.session, limit=limit, offset=offset
    )}


def platform_worker(authorization: str | None = Header(None), uow=Depends(get_uow)):
    token = authorization.removeprefix("Bearer ") if authorization and authorization.startswith("Bearer ") else None
    return ApplicationAutomationService.authenticate_worker(token, uow)


def _cached_platform_worker(authorization: str | None):
    token = authorization.removeprefix("Bearer ") if authorization and authorization.startswith("Bearer ") else None
    return ApplicationAutomationService.cached_worker(token)


@router.post("/worker/heartbeat")
def worker_heartbeat(authorization: str | None = Header(None), uow=Depends(get_uow)):
    from backend.app.services import worker_idle
    # A known worker's heartbeat is kept in memory: no database round trip, no write.
    cached = _cached_platform_worker(authorization)
    if cached is not None:
        return {"ok": True, "server_time": worker_idle.mark_seen(cached.id)}
    worker = platform_worker(authorization, uow)
    worker.last_seen_at = worker_idle.mark_seen(worker.id)
    uow.commit()
    return {"ok": True, "server_time": worker.last_seen_at}


@router.post("/jobs/{job_id}/readiness")
def review_readiness(job_id: UUID, payload: ReadinessReviewInput, auth=Depends(require_csrf), uow=Depends(get_uow)):
    return policy.record_readiness(auth[0].id, job_id, payload, uow)


@router.post("/preparation", response_model=PreparationRead)
def prepare(payload: PreparationInput, auth=Depends(require_csrf), uow=Depends(get_uow)):
    return PreparationService.create(auth[0].id, payload, uow)


@router.post("/worker/preparation/claim")
def claim_preparation(worker=Depends(platform_worker), uow=Depends(get_uow)):
    return PreparationService.claim(worker, uow)


@router.post("/worker/preparation/{task_id}/complete", response_model=PreparationRead)
def complete_preparation(task_id: UUID, payload: PreparationCompletion, worker=Depends(platform_worker), uow=Depends(get_uow)):
    return PreparationService.complete(worker, task_id, payload, uow)


@router.post("/worker/reviews")
def review_quality(payload: QualityReviewInput, worker=Depends(platform_worker), uow=Depends(get_uow)):
    return policy.record_quality(worker, payload, uow)


@router.post("/worker/discovery/batches", response_model=CandidateBatchRead)
def worker_intake(payload: CandidateBatchInput, worker=Depends(platform_worker), uow=Depends(get_uow)):
    if "DISCOVERY" not in worker.capabilities:
        raise StudentSuccessfulException(403, "WORKER_CAPABILITY_REQUIRED", "Discovery capability required")
    return DiscoveryIntakeService.ingest(worker.user_id, payload, uow, actor="WORKER")


@router.get("/worker/review-packets/{revision_id}")
def review_packet(revision_id: UUID, worker=Depends(platform_worker), uow=Depends(get_uow)):
    from sqlalchemy import select

    from backend.app.models.automation import ApplicationAttempt, ApplicationAutomationJob
    from backend.app.models.tailored_resume import TailoredResumeRevision, TailoredResumeRun
    from backend.app.services.preparation import packet
    if "REVIEW" not in worker.capabilities:
        raise StudentSuccessfulException(403, "WORKER_CAPABILITY_REQUIRED", "Review capability required")
    row = uow.session.execute(select(TailoredResumeRevision, TailoredResumeRun).join(TailoredResumeRun, TailoredResumeRun.id == TailoredResumeRevision.run_id)
        .where(TailoredResumeRevision.id == revision_id, TailoredResumeRun.user_id == worker.user_id)).first()
    if row is None:
        raise StudentSuccessfulException(404, "TAILORED_RESUME_NOT_FOUND", "Tailored resume not found")
    revision, run = row
    data, _ = packet(worker.user_id, run.job_id, run.source_resume_version_id, uow)
    attempt = uow.session.scalar(select(ApplicationAttempt).join(ApplicationAutomationJob,
        ApplicationAutomationJob.id == ApplicationAttempt.automation_job_id).where(
        ApplicationAutomationJob.user_id == worker.user_id, ApplicationAutomationJob.tailored_revision_id == revision.id,
        ApplicationAttempt.plan_sha256.is_not(None)).order_by(ApplicationAttempt.created_at.desc(), ApplicationAttempt.id).limit(1))
    return {"packet": data, "answers": {"attempt_id": str(attempt.id), "plan": attempt.fill_plan, "sha256": attempt.plan_sha256} if attempt else None,
            "pdf_sha256": revision.pdf_sha256, "docx_sha256": revision.docx_sha256,
            "requirements_sha256": run.job_snapshot_sha256, "factbook_sha256": run.factbook_sha256}


@router.get("/worker/review-queue")
def review_queue(authorization: str | None = Header(None), uow=Depends(get_uow)):
    """Tailored-resume revisions whose latest filled plan has no review for that exact plan yet."""

    from sqlalchemy import select

    from backend.app.models.automation import ApplicationAttempt, ApplicationAutomationJob
    from backend.app.models.platform import ResumeQualityReview
    from backend.app.services import worker_idle
    cached = _cached_platform_worker(authorization)
    if cached is not None and "REVIEW" in cached.capabilities and worker_idle.known_idle(cached.user_id, "review"):
        return {"revision_ids": []}  # nothing was written since the last empty check this hour
    worker = platform_worker(authorization, uow)
    if "REVIEW" not in worker.capabilities:
        raise StudentSuccessfulException(403, "WORKER_CAPABILITY_REQUIRED", "Review capability required")
    rows = uow.session.execute(
        select(ApplicationAutomationJob.tailored_revision_id, ApplicationAttempt.plan_sha256)
        .join(ApplicationAttempt, ApplicationAttempt.automation_job_id == ApplicationAutomationJob.id)
        .where(ApplicationAutomationJob.user_id == worker.user_id,
               ApplicationAutomationJob.status.in_(("AWAITING_APPROVAL", "SUBMITTING", "FILLING", "READY_TO_APPLY")),
               ApplicationAutomationJob.tailored_revision_id.is_not(None),
               ApplicationAttempt.attempt_number == ApplicationAutomationJob.attempt_count,
               ApplicationAttempt.plan_sha256.is_not(None))
        .limit(50)).all()
    reviewed = set(uow.session.execute(select(ResumeQualityReview.revision_id, ResumeQualityReview.answers_sha256)
        .where(ResumeQualityReview.user_id == worker.user_id)).all())
    pending = sorted({str(revision) for revision, plan in rows if (revision, plan) not in reviewed})
    if not pending:
        worker_idle.mark_idle(worker.user_id, "review")
    return {"revision_ids": pending[:20]}


@router.get("/worker/review-packets/{revision_id}/{file_format}")
def review_artifact(revision_id: UUID, file_format: str, worker=Depends(platform_worker), uow=Depends(get_uow)):
    from backend.app.services.tailored_resume import TailoredResumeService
    if "REVIEW" not in worker.capabilities or file_format not in {"pdf", "docx"}:
        raise StudentSuccessfulException(403, "WORKER_CAPABILITY_REQUIRED", "Review artifact access required")
    data, _ = TailoredResumeService.read_file(worker.user_id, revision_id, file_format, uow)
    return Response(content=data, media_type="application/pdf" if file_format == "pdf" else "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.get("/retention/preview")
def retention_preview(user=Depends(get_current_user), uow=Depends(get_uow)):
    from backend.app.services.retention import RetentionService
    return RetentionService.preview(user.id, uow)


@router.get("/sync/{resource}")
def sync_delta(resource: str, cursor: str | None = None, since: datetime | None = None,
               limit: int = Query(50, ge=1, le=100), user=Depends(get_current_user), uow=Depends(get_uow)):
    from backend.app.services import sync
    if resource not in {"jobs", "applications"}:
        raise StudentSuccessfulException(404, "SYNC_RESOURCE_NOT_FOUND", "Unknown sync resource")
    return sync.page(user.id, uow, resource=resource, cursor=cursor, since=since, limit=limit)
