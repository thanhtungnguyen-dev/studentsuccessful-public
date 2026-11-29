"""Personal platform policy, shared intake and transfer accounting foundations."""
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from backend.app.models.base import Base, generate_uuid, utc_now


def _id():
    return Column(UUID(as_uuid=True), primary_key=True, default=generate_uuid, server_default=text("gen_random_uuid()"))


def _owner():
    return Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)


def _created():
    return Column(DateTime(timezone=True), nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP"))


class PlatformPreference(Base):
    __tablename__ = "platform_preferences"
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    version = Column(Integer, nullable=False, default=1, server_default="1")
    paused = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    timezone = Column(String(100), nullable=False, default="America/Edmonton", server_default="America/Edmonton")
    daily_bytes = Column(Integer, nullable=False, default=52428800, server_default="52428800")
    critical_bytes = Column(Integer, nullable=False, default=5242880, server_default="5242880")
    schedules = Column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now, server_default=text("CURRENT_TIMESTAMP"))
    __table_args__ = (CheckConstraint("version >= 1 AND daily_bytes >= 1048576 AND critical_bytes >= 65536 AND critical_bytes < daily_bytes", name="ck_platform_preference_limits"),)


class DiscoveryBatch(Base):
    __tablename__ = "discovery_batches"
    id = _id()
    user_id = _owner()
    request_key = Column(String(100), nullable=False)
    payload_sha256 = Column(String(64), nullable=False)
    actor = Column(String(20), nullable=False)
    results = Column(JSONB, nullable=False, default=list)
    created_at = _created()
    __table_args__ = (UniqueConstraint("user_id", "request_key", name="uq_discovery_batch_request"),)


class DiscoveryCandidate(Base):
    __tablename__ = "discovery_candidates"
    id = _id()
    user_id = _owner()
    batch_id = Column(UUID(as_uuid=True), ForeignKey("discovery_batches.id", ondelete="CASCADE"), nullable=False)
    discovery_id = Column("discovery_key", String(100), nullable=False)
    identity_sha256 = Column(String(64), nullable=False)
    source_url = Column(String(1000), nullable=False)
    application_url = Column(String(1000), nullable=True)
    title = Column(String(200), nullable=False)
    company = Column(String(150), nullable=False)
    facts = Column(JSONB, nullable=False)
    status = Column(String(20), nullable=False, default="UNVERIFIED", server_default="UNVERIFIED")
    reason = Column(String(100), nullable=False)
    canonical_job_id = Column(UUID(as_uuid=True), ForeignKey("normalized_jobs.id", ondelete="SET NULL"), nullable=True)
    created_at = _created()
    __table_args__ = (
        CheckConstraint("status IN ('UNVERIFIED','LINKED','REJECTED','REVIEW')", name="ck_discovery_candidate_status"),
        UniqueConstraint("batch_id", "discovery_key", name="uq_discovery_item_id"),
        Index("idx_discovery_candidate_identity", "user_id", "identity_sha256"),
    )


class TransferReservation(Base):
    __tablename__ = "transfer_reservations"
    id = _id()
    user_id = _owner()
    request_key = Column(String(100), nullable=False)
    day = Column(Date, nullable=False)
    direction = Column(String(12), nullable=False)
    reserved_bytes = Column(Integer, nullable=False)
    actual_bytes = Column(Integer, nullable=True)
    critical = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    state = Column(String(12), nullable=False, default="RESERVED", server_default="RESERVED")
    created_at = _created()
    __table_args__ = (
        UniqueConstraint("user_id", "request_key", name="uq_transfer_request"),
        CheckConstraint("reserved_bytes >= 0 AND (actual_bytes IS NULL OR actual_bytes >= 0)", name="ck_transfer_bytes"),
        CheckConstraint("state IN ('RESERVED','SETTLED','CANCELLED') AND direction IN ('UPLOAD','DOWNLOAD')", name="ck_transfer_state"),
        Index("idx_transfer_owner_day", "user_id", "day"),
    )


class JobReadinessReview(Base):
    __tablename__ = "job_readiness_reviews"
    id = _id()
    user_id = _owner()
    job_id = Column(UUID(as_uuid=True), ForeignKey("normalized_jobs.id", ondelete="CASCADE"), nullable=False)
    requirements_sha256 = Column(String(64), nullable=False)
    authorization_sha256 = Column(String(64), nullable=False)
    compatible = Column(Boolean, nullable=False)
    created_at = _created()
    __table_args__ = (Index("idx_readiness_owner_job", "user_id", "job_id", "created_at"),)


class ResumeQualityReview(Base):
    __tablename__ = "resume_quality_reviews"
    id = _id()
    user_id = _owner()
    revision_id = Column(UUID(as_uuid=True), ForeignKey("tailored_resume_revisions.id", ondelete="CASCADE"), nullable=False)
    reviewer_id = Column(UUID(as_uuid=True), ForeignKey("automation_worker_tokens.id", ondelete="RESTRICT"), nullable=False)
    request_key = Column(String(100), nullable=False)
    pdf_sha256 = Column(String(64), nullable=False)
    docx_sha256 = Column(String(64), nullable=False)
    requirements_sha256 = Column(String(64), nullable=False)
    factbook_sha256 = Column(String(64), nullable=False)
    answers_sha256 = Column(String(64), nullable=False)
    verdict = Column(String(30), nullable=False)
    reasons = Column(JSONB, nullable=False)
    created_at = _created()
    __table_args__ = (
        UniqueConstraint("user_id", "request_key", name="uq_quality_review_request"),
        CheckConstraint("verdict IN ('PASS','REVISION_REQUIRED','HUMAN_REVIEW_REQUIRED','FAIL')", name="ck_quality_review_verdict"),
        Index("idx_quality_review_revision", "user_id", "revision_id", "created_at"),
    )


class LocalPreparationTask(Base):
    __tablename__ = "local_preparation_tasks"
    id = _id()
    user_id = _owner()
    job_id = Column(UUID(as_uuid=True), ForeignKey("normalized_jobs.id", ondelete="RESTRICT"), nullable=False)
    resume_version_id = Column(UUID(as_uuid=True), ForeignKey("resume_versions.id", ondelete="RESTRICT"), nullable=False)
    request_key = Column(String(100), nullable=False)
    input_sha256 = Column(String(64), nullable=False)
    kind = Column(String(12), nullable=False, default="TAILOR", server_default="TAILOR")
    status = Column(String(15), nullable=False, default="PENDING", server_default="PENDING")
    generation = Column(Integer, nullable=False, default=0, server_default="0")
    lease_token_id = Column(UUID(as_uuid=True), nullable=True)
    lease_expires_at = Column(DateTime(timezone=True), nullable=True)
    completion_sha256 = Column(String(64), nullable=True)
    result_run_id = Column(UUID(as_uuid=True), ForeignKey("tailored_resume_runs.id", ondelete="SET NULL"), nullable=True)
    created_at = _created()
    __table_args__ = (
        UniqueConstraint("user_id", "request_key", name="uq_preparation_request"),
        CheckConstraint("kind = 'TAILOR' AND status IN ('PENDING','CLAIMED','COMPLETED','CANCELLED') AND generation >= 0", name="ck_preparation_task_state"),
        Index("idx_preparation_claim", "user_id", "status", "created_at"),
    )


class CleanupDeletion(Base):
    __tablename__ = "cleanup_deletions"
    id = _id()
    user_id = _owner()
    storage_key = Column(String(500), nullable=False)
    state = Column(String(12), nullable=False, default="PENDING", server_default="PENDING")
    attempts = Column(Integer, nullable=False, default=0, server_default="0")
    lease_token = Column(UUID(as_uuid=True), nullable=True)
    lease_expires_at = Column(DateTime(timezone=True), nullable=True)
    last_error = Column(String(100), nullable=True)
    retry_after = Column(DateTime(timezone=True), nullable=True)
    created_at = _created()
    __table_args__ = (
        UniqueConstraint("user_id", "storage_key", name="uq_cleanup_storage_key"),
        CheckConstraint("state IN ('PENDING','DELETED','FAILED') AND attempts BETWEEN 0 AND 5", name="ck_cleanup_state"),
    )
