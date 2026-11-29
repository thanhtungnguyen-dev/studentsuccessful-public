"""Application automation queue, attempts, per-application answers, event ledger.

Automation status is a workflow state independent of ``applications.current_status``.
A partial unique index allows at most one submit-permitted/submitted attempt per
automation job, so a duplicate submission is impossible at the database level.
"""

from sqlalchemy import (
    CHAR,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from backend.app.models.base import Base, generate_uuid, utc_now

AUTOMATION_STATUSES = (
    "DISCOVERED", "ELIGIBILITY_REVIEW", "TAILORING", "ATS_CHECKED", "READY_TO_APPLY",
    "FILLING", "NEEDS_HUMAN", "AWAITING_APPROVAL", "SUBMITTING", "SUBMISSION_UNVERIFIED",
    "SUBMITTED_CONFIRMED", "FAILED", "SKIPPED",
)
AUTOMATION_MODES = ("DRY_RUN", "ASSISTED", "AUTO_SUBMIT_APPROVED", "PREPARE_ONLY")
ATTEMPT_STATUSES = (
    "FILLING", "PAUSED", "AWAITING_APPROVAL", "SUBMIT_PERMITTED", "SUBMITTED_CONFIRMED",
    "SUBMISSION_UNVERIFIED", "FAILED", "ABANDONED",
)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{value}'" for value in values) + ")"


def _id():
    return Column(UUID(as_uuid=True), primary_key=True, default=generate_uuid, server_default=text("gen_random_uuid()"))


def _created():
    return Column(DateTime(timezone=True), default=utc_now, nullable=False, server_default=text("CURRENT_TIMESTAMP"))


def _updated():
    return Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class AutomationWorkerToken(Base):
    __tablename__ = "automation_worker_tokens"

    id = _id()
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_sha256 = Column(CHAR(64), nullable=False)
    label = Column(String(80), nullable=False)
    capabilities = Column(JSONB, nullable=False, default=lambda: ["APPLY"], server_default=text("'[\"APPLY\"]'::jsonb"))
    expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = _created()
    last_seen_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("token_sha256", name="uq_automation_worker_token_hash"),
        CheckConstraint("jsonb_typeof(capabilities) = 'array' AND jsonb_array_length(capabilities) > 0 "
                        "AND capabilities <@ '[\"APPLY\",\"DISCOVERY\",\"TAILOR\",\"REVIEW\"]'::jsonb "
                        "AND NOT capabilities @> '[\"TAILOR\",\"REVIEW\"]'::jsonb", name="ck_worker_capabilities"),
        CheckConstraint("token_sha256 ~ '^[0-9a-f]{64}$'", name="ck_automation_worker_token_hash"),
        Index("idx_automation_worker_tokens_user", "user_id"),
    )


class ApplicationAutomationJob(Base):
    __tablename__ = "application_automation_jobs"

    id = _id()
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    job_id = Column(UUID(as_uuid=True), ForeignKey("normalized_jobs.id", ondelete="RESTRICT"), nullable=False)
    tailored_revision_id = Column(
        UUID(as_uuid=True), ForeignKey("tailored_resume_revisions.id", ondelete="SET NULL"), nullable=True
    )
    application_id = Column(UUID(as_uuid=True), ForeignKey("applications.id", ondelete="SET NULL"), nullable=True)
    # The prepared package (cover letter + reviewed answers) this application uses, if any.
    application_draft_id = Column(
        UUID(as_uuid=True), ForeignKey("application_drafts.id", ondelete="SET NULL"), nullable=True
    )
    application_url = Column(String(2000), nullable=False)
    canonical_url = Column(String(2000), nullable=False)
    portal = Column(String(20), nullable=False)
    site_policy = Column(String(30), nullable=False)
    mode = Column(String(30), nullable=False)
    status = Column(String(30), nullable=False)
    status_reason = Column(String(500), nullable=True)
    approved_plan_sha256 = Column(CHAR(64), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    lease_token_id = Column(UUID(as_uuid=True), nullable=True)
    lease_expires_at = Column(DateTime(timezone=True), nullable=True)
    attempt_count = Column(Integer, nullable=False, default=0, server_default=text("0"))
    created_at = _created()
    updated_at = _updated()

    __table_args__ = (
        UniqueConstraint("user_id", "canonical_url", name="uq_automation_job_user_url"),
        CheckConstraint(_in("status", AUTOMATION_STATUSES), name="ck_automation_job_status"),
        CheckConstraint(_in("mode", AUTOMATION_MODES), name="ck_automation_job_mode"),
        CheckConstraint(_in("portal", ("GREENHOUSE", "LEVER", "ASHBY", "GENERIC")), name="ck_automation_job_portal"),
        CheckConstraint(
            _in("site_policy", ("AUTOMATION_ALLOWED", "PREPARE_ONLY", "PROHIBITED")),
            name="ck_automation_job_site_policy",
        ),
        CheckConstraint(
            "(approved_plan_sha256 IS NULL AND approved_at IS NULL) OR "
            "(approved_plan_sha256 ~ '^[0-9a-f]{64}$' AND approved_at IS NOT NULL)",
            name="ck_automation_job_approval",
        ),
        CheckConstraint("attempt_count >= 0", name="ck_automation_job_attempt_count"),
        Index("idx_automation_jobs_user_status", "user_id", "status"),
        Index("idx_automation_jobs_user_updated", "user_id", "updated_at"),
    )


class ApplicationAttempt(Base):
    __tablename__ = "application_attempts"

    id = _id()
    automation_job_id = Column(
        UUID(as_uuid=True), ForeignKey("application_automation_jobs.id", ondelete="CASCADE"), nullable=False
    )
    attempt_number = Column(Integer, nullable=False)
    idempotency_key = Column(CHAR(64), nullable=False)
    status = Column(String(30), nullable=False)
    detected_fields = Column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    fill_plan = Column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    plan_sha256 = Column(CHAR(64), nullable=True)
    signals = Column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    page_url = Column(String(2000), nullable=True)
    screenshot_keys = Column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    submit_permitted_at = Column(DateTime(timezone=True), nullable=True)
    submit_clicked_at = Column(DateTime(timezone=True), nullable=True)
    confirmation = Column(JSONB, nullable=True)
    error = Column(String(500), nullable=True)
    created_at = _created()
    updated_at = _updated()
    finished_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("automation_job_id", "attempt_number", name="uq_application_attempt_number"),
        UniqueConstraint("idempotency_key", name="uq_application_attempt_idempotency"),
        CheckConstraint(_in("status", ATTEMPT_STATUSES), name="ck_application_attempt_status"),
        CheckConstraint("attempt_number > 0", name="ck_application_attempt_number"),
        CheckConstraint(
            "status <> 'SUBMITTED_CONFIRMED' OR (confirmation IS NOT NULL AND submit_clicked_at IS NOT NULL)",
            name="ck_application_attempt_confirmation_evidence",
        ),
        Index(
            "uq_application_attempt_single_submission",
            "automation_job_id",
            unique=True,
            postgresql_where=text(
                "status IN ('SUBMIT_PERMITTED', 'SUBMITTED_CONFIRMED', 'SUBMISSION_UNVERIFIED')"
            ),
        ),
        Index("idx_application_attempts_job", "automation_job_id"),
    )


class ApplicationQuestionAnswer(Base):
    """One question seen on one application, with the user's answer for it."""

    __tablename__ = "application_question_answers"

    id = _id()
    automation_job_id = Column(
        UUID(as_uuid=True), ForeignKey("application_automation_jobs.id", ondelete="CASCADE"), nullable=False
    )
    fingerprint = Column(String(100), nullable=False)
    question_text = Column(Text, nullable=False)
    field_type = Column(String(20), nullable=False)
    options = Column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    required = Column(Boolean, nullable=False, default=False, server_default=text("FALSE"))
    kind = Column(String(40), nullable=False)
    risk_level = Column(String(10), nullable=False)
    answer_value = Column(Text, nullable=True)
    created_at = _created()
    updated_at = _updated()

    __table_args__ = (
        UniqueConstraint("automation_job_id", "fingerprint", name="uq_application_question_fingerprint"),
        CheckConstraint(_in("risk_level", ("LOW", "REVIEW", "SENSITIVE")), name="ck_application_question_risk"),
        CheckConstraint(
            "answer_value IS NULL OR char_length(answer_value) <= 10000", name="ck_application_question_answer_size"
        ),
        Index("idx_application_questions_job", "automation_job_id"),
    )


class ApplicationAutomationEvent(Base):
    """Insert-only ledger of every automation state change and decision."""

    __tablename__ = "application_automation_events"

    id = _id()
    automation_job_id = Column(
        UUID(as_uuid=True), ForeignKey("application_automation_jobs.id", ondelete="CASCADE"), nullable=False
    )
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    event_type = Column(String(40), nullable=False)
    from_status = Column(String(30), nullable=True)
    to_status = Column(String(30), nullable=True)
    actor = Column(String(20), nullable=False)
    detail = Column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    created_at = _created()

    __table_args__ = (
        CheckConstraint(_in("actor", ("USER", "WORKER", "SYSTEM")), name="ck_automation_event_actor"),
        Index("idx_automation_events_job_created", "automation_job_id", "created_at"),
    )


__all__ = [
    "AutomationWorkerToken",
    "ApplicationAutomationJob",
    "ApplicationAttempt",
    "ApplicationQuestionAnswer",
    "ApplicationAutomationEvent",
]
