"""Email reader connections, immutable recruiting mail events, proposals, and the
append-only application stage history (Slice C).

No mailbox credentials are stored: an external reader (e.g. a Gemini automation)
pushes bounded message summaries using a revocable import token.
"""

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from backend.app.models.base import Base, generate_uuid, utc_now

STAGES = ("APPLIED", "OA", "RECRUITER_SCREEN", "INTERVIEW_UNKNOWN", "R1", "R2", "R3_PLUS", "OFFER", "REJECTION", "WITHDRAWAL")
_STAGE_SQL = ", ".join("'" + stage + "'" for stage in STAGES)


def _id():
    return Column(UUID(as_uuid=True), primary_key=True, default=generate_uuid, server_default=text("gen_random_uuid()"))


def _created():
    return Column(DateTime(timezone=True), default=utc_now, nullable=False, server_default=text("CURRENT_TIMESTAMP"))


def _user():
    return Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)


class MailConnection(Base):
    __tablename__ = "mail_connections"

    id = _id()
    user_id = _user()
    provider = Column(String(30), nullable=False)
    label = Column(String(80), nullable=False)
    token_sha256 = Column(CHAR(64), nullable=False)
    created_at = _created()
    last_sync_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("token_sha256", name="uq_mail_connection_token"),
        CheckConstraint("provider IN ('GEMINI_GMAIL', 'SCRIPT_GMAIL')", name="ck_mail_connection_provider"),
        CheckConstraint("token_sha256 ~ '^[0-9a-f]{64}$'", name="ck_mail_connection_token"),
        Index("idx_mail_connections_user", "user_id"),
    )


class RecruitingMailEvent(Base):
    """One classified message; insert-only. Non-recruiting mail keeps no subject or text."""

    __tablename__ = "recruiting_mail_events"

    id = _id()
    user_id = _user()
    connection_id = Column(UUID(as_uuid=True), ForeignKey("mail_connections.id", ondelete="SET NULL"), nullable=True)
    source = Column(String(20), nullable=False)
    mailbox_scope = Column(String(200), nullable=False, server_default=text("'manual'"), default="manual")
    event_index = Column(Integer, nullable=False, server_default=text("0"), default=0)
    occurred_at = Column(DateTime(timezone=True), nullable=True)
    provider_message_key = Column(String(200), nullable=False)
    thread_key = Column(String(200), nullable=True)
    sender_domain = Column(String(255), nullable=True)
    subject = Column(String(500), nullable=True)
    received_at = Column(DateTime(timezone=True), nullable=False)
    event_type = Column(String(40), nullable=False)
    classifier = Column(String(30), nullable=False)
    parser_version = Column(String(40), nullable=False)
    confidence = Column(Numeric(3, 2), nullable=False)
    classification_reason = Column(String(300), nullable=False)
    evidence_excerpt = Column(String(300), nullable=True)
    reader_suggested_type = Column(String(40), nullable=True)
    match_method = Column(String(20), nullable=False)
    match_confidence = Column(Numeric(3, 2), nullable=False)
    match_reason = Column(String(300), nullable=False)
    match_candidates = Column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    created_at = _created()

    __table_args__ = (
        UniqueConstraint("user_id", "mailbox_scope", "provider_message_key", "event_index", name="uq_mail_event_identity"),
        CheckConstraint("event_index BETWEEN 0 AND 19", name="ck_mail_event_index"),
        CheckConstraint("source IN ('READER', 'PASTE')", name="ck_mail_event_source"),
        CheckConstraint(
            "confidence BETWEEN 0 AND 1 AND match_confidence BETWEEN 0 AND 1", name="ck_mail_event_confidence"
        ),
        Index("idx_mail_events_user_thread", "user_id", "thread_key"),
    )


class MailEventProposal(Base):
    __tablename__ = "mail_event_proposals"

    id = _id()
    user_id = _user()
    mail_event_id = Column(
        UUID(as_uuid=True), ForeignKey("recruiting_mail_events.id", ondelete="CASCADE"), nullable=False
    )
    application_id = Column(UUID(as_uuid=True), ForeignKey("applications.id", ondelete="SET NULL"), nullable=True)
    event_type = Column(String(40), nullable=False)
    status = Column(String(20), nullable=False, default="PENDING", server_default=text("'PENDING'"))
    decided_by = Column(String(20), nullable=True)
    decided_at = Column(DateTime(timezone=True), nullable=True)
    outcome_note = Column(String(300), nullable=True)
    created_at = _created()

    __table_args__ = (
        UniqueConstraint("mail_event_id", "event_type", name="uq_mail_proposal_event_type"),
        CheckConstraint("status IN ('PENDING', 'ACCEPTED', 'IGNORED', 'AUTO_APPLIED')", name="ck_mail_proposal_status"),
        CheckConstraint(
            "(status = 'PENDING' AND decided_at IS NULL) OR (status <> 'PENDING' AND decided_at IS NOT NULL)",
            name="ck_mail_proposal_decision",
        ),
        Index("idx_mail_proposals_user_status", "user_id", "status"),
    )


class ApplicationStageEvent(Base):
    """Append-only stage history: what was reached is never erased by a later outcome."""

    __tablename__ = "application_stage_events"

    id = _id()
    user_id = _user()
    application_id = Column(UUID(as_uuid=True), ForeignKey("applications.id", ondelete="CASCADE"), nullable=False)
    stage = Column(String(20), nullable=False)
    phase = Column(String(12), nullable=True)
    rejection_stage = Column(String(20), nullable=True)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    source = Column(String(12), nullable=False)
    mail_event_id = Column(
        UUID(as_uuid=True), ForeignKey("recruiting_mail_events.id", ondelete="SET NULL"), nullable=True
    )
    note = Column(Text, nullable=True)
    created_at = _created()

    __table_args__ = (
        CheckConstraint(f"stage IN ({_STAGE_SQL})", name="ck_stage_event_stage"),
        CheckConstraint("phase IS NULL OR phase IN ('INVITED', 'COMPLETED', 'RESCHEDULED', 'CANCELLED')", name="ck_stage_event_phase"),
        CheckConstraint("source IN ('MANUAL', 'EMAIL', 'BROWSER')", name="ck_stage_event_source"),
        CheckConstraint("(stage = 'REJECTION') = (rejection_stage IS NOT NULL)", name="ck_stage_event_rejection_stage"),
        Index(
            "uq_stage_event_mail", "mail_event_id", "stage", unique=True,
            postgresql_where=text("mail_event_id IS NOT NULL"),
        ),
        Index("idx_stage_events_application", "application_id", "occurred_at"),
        Index("idx_stage_events_user", "user_id"),
    )


__all__ = ["MailConnection", "RecruitingMailEvent", "MailEventProposal", "ApplicationStageEvent"]
