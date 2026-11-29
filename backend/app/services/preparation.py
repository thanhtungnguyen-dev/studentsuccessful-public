"""Leased local tailoring handoff; model execution never runs in this service."""
from datetime import timedelta

from sqlalchemy import or_, select

from backend.app.core.exceptions import StudentSuccessfulException
from backend.app.domain.contracts import content_hash
from backend.app.models.base import utc_now
from backend.app.models.job import NormalizedJob
from backend.app.models.platform import LocalPreparationTask
from backend.app.models.user import User
from backend.app.repositories.resume import ResumeRepository
from backend.app.schemas.platform import PreparationRead
from backend.app.services.job import JobService
from backend.app.services.platform import PlatformService
from backend.app.services.tailored_resume import TailoredResumeService, _job_snapshot
from backend.app.services.tailoring.documents import TailorProposal
from backend.app.services.tailoring.factbook_builder import FactBookBuilder


def packet(owner, job_id, version_id, uow):
    job = JobService.get_active(job_id, uow, owner)
    version = ResumeRepository(uow.session).owned_version(owner, version_id)
    if version is None:
        raise StudentSuccessfulException(404, "RESUME_VERSION_NOT_FOUND", "Resume version not found")
    facts = FactBookBuilder(uow.session).build(owner, version)
    snapshot = _job_snapshot(job)
    # The rendering snapshot is bounded, but independent review must inspect
    # the full official text. Its full hash also invalidates edits beyond the excerpt.
    data = dict(job={**snapshot.as_json(), "description": job.description}, facts=facts.as_json(), source_resume_sha256=version.file_hash_sha256)
    return data, content_hash(data)


class PreparationService:
    @staticmethod
    def create(owner, payload, uow):
        session = uow.session
        session.scalar(select(User.id).where(User.id == owner).with_for_update())
        previous = session.scalar(select(LocalPreparationTask).where(LocalPreparationTask.user_id == owner, LocalPreparationTask.request_key == payload.request_key))
        if previous:
            if (previous.job_id, previous.resume_version_id) != (payload.job_id, payload.resume_version_id):
                raise StudentSuccessfulException(409, "PREPARATION_IDEMPOTENCY_CONFLICT", "Task key was used for different inputs")
            return PreparationRead.model_validate(previous, from_attributes=True)
        session.scalar(select(NormalizedJob.id).where(NormalizedJob.id == payload.job_id).with_for_update())
        _, digest = packet(owner, payload.job_id, payload.resume_version_id, uow)
        duplicate = session.scalar(select(LocalPreparationTask.id).where(LocalPreparationTask.user_id == owner,
            LocalPreparationTask.input_sha256 == digest, LocalPreparationTask.status.in_(("PENDING", "CLAIMED"))))
        if duplicate:
            raise StudentSuccessfulException(409, "PREPARATION_ALREADY_QUEUED", "These exact inputs are already queued")
        row = LocalPreparationTask(user_id=owner, job_id=payload.job_id, resume_version_id=payload.resume_version_id,
                                   request_key=payload.request_key, input_sha256=digest)
        session.add(row)
        session.flush()
        result = PreparationRead.model_validate(row, from_attributes=True)
        uow.commit()
        return result

    @staticmethod
    def claim(worker, uow):
        if "TAILOR" not in worker.capabilities:
            raise StudentSuccessfulException(403, "WORKER_CAPABILITY_REQUIRED", "Tailoring capability required")
        session = uow.session
        session.scalar(select(User.id).where(User.id == worker.user_id).with_for_update())
        if PlatformService.paused(worker.user_id, session):
            return None
        row = session.scalar(select(LocalPreparationTask).where(LocalPreparationTask.user_id == worker.user_id,
            or_(LocalPreparationTask.status == "PENDING", (LocalPreparationTask.status == "CLAIMED") & (LocalPreparationTask.lease_expires_at <= utc_now())))
            .order_by(LocalPreparationTask.created_at, LocalPreparationTask.id).with_for_update(skip_locked=True).limit(1))
        if row is None:
            return None
        row.status = "CLAIMED"
        row.generation += 1
        row.lease_token_id = worker.id
        row.lease_expires_at = utc_now() + timedelta(minutes=15)
        data, digest = packet(worker.user_id, row.job_id, row.resume_version_id, uow)
        if digest != row.input_sha256:
            row.status = "CANCELLED"
            uow.commit()
            return None
        session.flush()
        result = {**PreparationRead.model_validate(row, from_attributes=True).model_dump(mode="json"), "packet": data}
        uow.commit()
        return result

    @staticmethod
    def complete(worker, task_id, payload, uow):
        if "TAILOR" not in worker.capabilities:
            raise StudentSuccessfulException(403, "WORKER_CAPABILITY_REQUIRED", "Tailoring capability required")
        session = uow.session
        row = session.scalar(select(LocalPreparationTask).where(LocalPreparationTask.id == task_id, LocalPreparationTask.user_id == worker.user_id).with_for_update())
        if row is None:
            raise StudentSuccessfulException(404, "PREPARATION_NOT_FOUND", "Task not found")
        completion_digest = content_hash(payload.proposal)
        if row.status == "COMPLETED" and row.generation == payload.generation and row.lease_token_id == worker.id and row.input_sha256 == payload.input_sha256:
            if row.completion_sha256 != completion_digest:
                raise StudentSuccessfulException(409, "PREPARATION_RESULT_CONFLICT", "Completion replay has different content")
            return PreparationRead.model_validate(row, from_attributes=True)
        if row.status != "CLAIMED" or row.generation != payload.generation or row.lease_token_id != worker.id or row.lease_expires_at <= utc_now():
            raise StudentSuccessfulException(409, "PREPARATION_LEASE_EXPIRED", "This worker no longer owns the task")
        if PlatformService.paused(worker.user_id, session):
            raise StudentSuccessfulException(409, "PLATFORM_PAUSED", "Preparation is paused")
        _, digest = packet(worker.user_id, row.job_id, row.resume_version_id, uow)
        if digest != row.input_sha256 or digest != payload.input_sha256:
            raise StudentSuccessfulException(409, "PREPARATION_INPUTS_CHANGED", "Evidence changed; prepare a new task")
        proposal = TailorProposal.model_validate(payload.proposal)

        class ReturnedProposal:
            name = "local_worker"
            model = None

            def propose(self, factbook, job):
                return proposal

        # The existing evidence guard/render/parser loop owns all output. This
        # provider returns typed data only; it has no shell/network/model tools.
        result, _ = TailoredResumeService.create(worker.user_id, row.job_id, row.resume_version_id, uow, provider=ReturnedProposal())
        # create() commits immutable artifacts idempotently. Re-check ownership
        # after its transaction boundary before recording the completion ack.
        session.refresh(row, with_for_update=True)
        if row.status != "CLAIMED" or row.generation != payload.generation or row.lease_token_id != worker.id or row.lease_expires_at <= utc_now():
            raise StudentSuccessfulException(409, "PREPARATION_LEASE_EXPIRED", "Task changed while rendering")
        row.completion_sha256 = completion_digest
        row.result_run_id = result.id
        row.status = "COMPLETED"
        session.flush()
        read = PreparationRead.model_validate(row, from_attributes=True)
        uow.commit()
        return read
