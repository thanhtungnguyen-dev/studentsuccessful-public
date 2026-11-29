"""Job-specific tailored resume runs and their immutable generated revisions.

A run never modifies the source ``ResumeVersion`` or any candidate fact.  Each
revision row is immutable once inserted (enforced by a PostgreSQL trigger in
migration ``a3f7c1d9e5b2``) and stores the structured document, the claim
provenance, the guard decisions, the local proxy report and the hashes of the
generated PDF/DOCX objects.
"""

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    Column,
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


class TailoredResumeRun(Base):
    __tablename__ = "tailored_resume_runs"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=generate_uuid,
        server_default=text("gen_random_uuid()"),
    )
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    job_id = Column(
        UUID(as_uuid=True), ForeignKey("normalized_jobs.id", ondelete="RESTRICT"), nullable=False
    )
    source_resume_version_id = Column(
        UUID(as_uuid=True), ForeignKey("resume_versions.id", ondelete="CASCADE"), nullable=False
    )
    source_resume_sha256 = Column(CHAR(64), nullable=False)
    job_snapshot = Column(JSONB, nullable=False)
    job_snapshot_sha256 = Column(CHAR(64), nullable=False)
    factbook_sha256 = Column(CHAR(64), nullable=False)
    rubric_version = Column(String(40), nullable=False)
    template = Column(String(40), nullable=False)
    provider = Column(String(40), nullable=False)
    provider_model = Column(String(100), nullable=True)
    provider_fallback_reason = Column(String(300), nullable=True)
    status = Column(String(20), nullable=False)
    stop_reason = Column(String(60), nullable=False)
    revision_count = Column(Integer, nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "job_id",
            "source_resume_version_id",
            "job_snapshot_sha256",
            "factbook_sha256",
            "rubric_version",
            "provider",
            name="uq_tailored_resume_run_inputs",
        ),
        CheckConstraint("status IN ('READY', 'BLOCKED')", name="ck_tailored_resume_run_status"),
        CheckConstraint(
            "revision_count BETWEEN 1 AND 3", name="ck_tailored_resume_run_revision_count"
        ),
        CheckConstraint(
            "job_snapshot_sha256 ~ '^[0-9a-f]{64}$' AND factbook_sha256 ~ '^[0-9a-f]{64}$' "
            "AND source_resume_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_tailored_resume_run_hashes",
        ),
        Index("idx_tailored_resume_runs_user_job", "user_id", "job_id"),
        Index("idx_tailored_resume_runs_source_version", "source_resume_version_id"),
    )


class TailoredResumeRevision(Base):
    __tablename__ = "tailored_resume_revisions"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=generate_uuid,
        server_default=text("gen_random_uuid()"),
    )
    run_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tailored_resume_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    revision_number = Column(Integer, nullable=False)
    document = Column(JSONB, nullable=False)
    claims = Column(JSONB, nullable=False)
    guard_decisions = Column(JSONB, nullable=False)
    changes = Column(JSONB, nullable=False)
    report = Column(JSONB, nullable=False)
    parseability_score = Column(Integer, nullable=False)
    coverage_score = Column(Integer, nullable=True)
    format_score = Column(Integer, nullable=False)
    eligibility_status = Column(String(20), nullable=False)
    pdf_storage_key = Column(String(500), nullable=False)
    pdf_sha256 = Column(CHAR(64), nullable=False)
    pdf_size_bytes = Column(Integer, nullable=False)
    docx_storage_key = Column(String(500), nullable=False)
    docx_sha256 = Column(CHAR(64), nullable=False)
    docx_size_bytes = Column(Integer, nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    __table_args__ = (
        UniqueConstraint("run_id", "revision_number", name="uq_tailored_resume_revision_number"),
        CheckConstraint(
            "revision_number BETWEEN 1 AND 3", name="ck_tailored_resume_revision_number"
        ),
        CheckConstraint(
            "jsonb_typeof(claims) = 'array' AND jsonb_array_length(claims) > 0",
            name="ck_tailored_resume_revision_claims",
        ),
        CheckConstraint(
            "parseability_score BETWEEN 0 AND 100 AND format_score BETWEEN 0 AND 100 AND "
            "(coverage_score IS NULL OR coverage_score BETWEEN 0 AND 100)",
            name="ck_tailored_resume_revision_scores",
        ),
        CheckConstraint(
            "eligibility_status IN ('COMPATIBLE', 'INCOMPATIBLE', 'UNKNOWN')",
            name="ck_tailored_resume_revision_eligibility",
        ),
        CheckConstraint(
            "pdf_sha256 ~ '^[0-9a-f]{64}$' AND docx_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_tailored_resume_revision_hashes",
        ),
        CheckConstraint(
            "pdf_size_bytes BETWEEN 1 AND 5242880 AND docx_size_bytes BETWEEN 1 AND 5242880",
            name="ck_tailored_resume_revision_sizes",
        ),
        Index("idx_tailored_resume_revisions_run", "run_id"),
    )


__all__ = ["TailoredResumeRun", "TailoredResumeRevision"]
