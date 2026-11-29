"""Final deterministic policy. A filled form or matching score is not eligibility."""
from datetime import timedelta

from sqlalchemy import select

from backend.app.core.exceptions import StudentSuccessfulException
from backend.app.domain.contracts import content_hash
from backend.app.ingestion.identity import canonical_url_fingerprint
from backend.app.ingestion.job_scope import ACCEPTED_POLICY_VERSIONS
from backend.app.models.base import utc_now
from backend.app.models.job import JobSourceObservation, NormalizedJob
from backend.app.models.platform import JobReadinessReview, ResumeQualityReview
from backend.app.models.profile import WorkAuthorization
from backend.app.models.tailored_resume import TailoredResumeRevision, TailoredResumeRun
from backend.app.repositories.resume import ResumeRepository
from backend.app.services.job import JobService
from backend.app.services.tailored_resume import _job_snapshot
from backend.app.services.tailoring.factbook_builder import FactBookBuilder


def requirements_hash(owner, job_id, uow):
    return _job_snapshot(JobService.get_active(job_id, uow, owner)).sha256()


def authorization_hash(owner, session):
    row = session.scalar(select(WorkAuthorization).where(WorkAuthorization.user_id == owner, WorkAuthorization.country_code == "CA"))
    if row is None or row.last_confirmed_at < utc_now() - timedelta(days=90):
        return None
    return content_hash(dict(id=str(row.id), status=row.authorization_status, current=row.requires_current_sponsorship,
                             future=row.requires_future_sponsorship, confirmed=row.last_confirmed_at.isoformat()))


def record_readiness(owner, job_id, payload, uow):
    digest = requirements_hash(owner, job_id, uow)
    if digest != payload.requirements_sha256:
        raise StudentSuccessfulException(409, "REQUIREMENTS_CHANGED", "Job requirements changed. Review them again.")
    auth = authorization_hash(owner, uow.session)
    if auth is None:
        raise StudentSuccessfulException(409, "AUTHORIZATION_REVIEW_REQUIRED", "Confirm your Canadian work authorization first.")
    row = JobReadinessReview(user_id=owner, job_id=job_id, requirements_sha256=digest, authorization_sha256=auth,
                             compatible=payload.authorization_reviewed and payload.availability_compatible)
    uow.session.add(row)
    uow.session.flush()
    result = dict(id=row.id, compatible=row.compatible, requirements_sha256=digest)
    uow.commit()
    return result


def record_quality(worker, payload, uow):
    if "REVIEW" not in worker.capabilities:
        raise StudentSuccessfulException(403, "WORKER_CAPABILITY_REQUIRED", "This worker cannot submit independent reviews")
    session = uow.session
    row = session.execute(select(TailoredResumeRevision, TailoredResumeRun)
        .join(TailoredResumeRun, TailoredResumeRun.id == TailoredResumeRevision.run_id)
        .where(TailoredResumeRevision.id == payload.revision_id, TailoredResumeRun.user_id == worker.user_id)).first()
    if row is None:
        raise StudentSuccessfulException(404, "TAILORED_RESUME_NOT_FOUND", "Tailored resume not found")
    revision, run = row
    expected = (revision.pdf_sha256, revision.docx_sha256, run.job_snapshot_sha256, run.factbook_sha256)
    actual = (payload.pdf_sha256, payload.docx_sha256, payload.requirements_sha256, payload.factbook_sha256)
    if expected != actual or requirements_hash(worker.user_id, run.job_id, uow) != run.job_snapshot_sha256:
        raise StudentSuccessfulException(409, "REVIEW_INPUTS_CHANGED", "Review must reference the exact current files and requirements")
    old = session.scalar(select(ResumeQualityReview).where(ResumeQualityReview.user_id == worker.user_id, ResumeQualityReview.request_key == payload.request_key))
    values = payload.model_dump(exclude={"request_key"}, mode="python")
    if old is not None:
        if any(getattr(old, name) != value for name, value in values.items()):
            raise StudentSuccessfulException(409, "REVIEW_IDEMPOTENCY_CONFLICT", "Review key describes different evidence")
        return dict(id=old.id, verdict=old.verdict)
    review = ResumeQualityReview(user_id=worker.user_id, reviewer_id=worker.id, **payload.model_dump())
    session.add(review)
    session.flush()
    result = dict(id=review.id, verdict=review.verdict)
    uow.commit()
    return result


def submission_reasons(job, attempt, uow):
    session = uow.session
    reasons = []
    normalized = session.get(NormalizedJob, job.job_id)
    if not normalized or not normalized.scope_eligible or normalized.scope_policy_version not in ACCEPTED_POLICY_VERSIONS:
        return ["The job is outside verified Canadian internship/co-op scope."]
    identities = set(session.scalars(select(JobSourceObservation.canonical_job_id).where(
        JobSourceObservation.application_url_fingerprint == canonical_url_fingerprint(normalized.application_url))))
    if identities - {normalized.id}:
        reasons.append("Conflicting canonical job identities require review before submission.")
    if not normalized.description:
        reasons.append("Refresh the full official requirements before automatic submission.")
    if not normalized.is_active or normalized.lifecycle != "ACTIVE" or normalized.last_verified_at < utc_now() - timedelta(hours=24):
        reasons.append("Verify that the official application is still open.")
    digest = requirements_hash(job.user_id, job.job_id, uow)
    auth = authorization_hash(job.user_id, session)
    review = session.scalar(select(JobReadinessReview).where(JobReadinessReview.user_id == job.user_id, JobReadinessReview.job_id == job.job_id)
        .order_by(JobReadinessReview.created_at.desc(), JobReadinessReview.id).limit(1))
    if auth is None or review is None or not review.compatible or review.authorization_sha256 != auth or review.requirements_sha256 != digest or review.created_at < utc_now() - timedelta(days=30):
        reasons.append("Review Canadian eligibility and availability against the current job requirements.")
    revision = session.get(TailoredResumeRevision, job.tailored_revision_id) if job.tailored_revision_id else None
    run = session.get(TailoredResumeRun, revision.run_id) if revision else None
    if revision is None or run is None or run.user_id != job.user_id or run.job_id != job.job_id or run.status != "READY" or run.job_snapshot_sha256 != digest:
        reasons.append("A current truthful tailored resume is required.")
        return reasons
    source = ResumeRepository(session).owned_version(job.user_id, run.source_resume_version_id)
    if source is None or FactBookBuilder(session).build(job.user_id, source).sha256() != run.factbook_sha256:
        reasons.append("Candidate evidence changed after resume preparation.")
    quality = session.scalar(select(ResumeQualityReview).where(ResumeQualityReview.user_id == job.user_id, ResumeQualityReview.revision_id == revision.id)
        .order_by(ResumeQualityReview.created_at.desc(), ResumeQualityReview.id).limit(1))
    if quality is None or quality.verdict != "PASS" or quality.answers_sha256 != attempt.plan_sha256 or quality.requirements_sha256 != digest:
        reasons.append("An independent review of these exact files and answers is required.")
    return reasons
