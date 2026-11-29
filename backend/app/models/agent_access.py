"""Owner-issued, revocable AI-agent grants, their audit trail, and grounded application drafts.

Provider-neutral: ``agent_kind`` is a display label only; no domain logic branches on it.
Tokens are stored as SHA-256 hashes and always expire (at most 31 days).
"""

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from backend.app.models.base import Base, generate_uuid, utc_now

AGENT_KINDS = ("CLAUDE", "CHATGPT", "GEMINI", "ANTIGRAVITY", "OTHER")
AGENT_SCOPES = ("candidate:read", "applications:read", "applications:prepare")
# Sections of the candidate context an owner can release. Contact details and
# owner-approved sensitive answers are separate, opt-in sections.
CONTEXT_SECTIONS = (
    "identity", "contact", "education", "employment", "projects", "skills",
    "resume_evidence", "work_authorization", "preferences", "answers", "sensitive_answers",
)
DEFAULT_SECTIONS = ("identity", "education", "employment", "projects", "skills", "resume_evidence")
ACCESS_OUTCOMES = ("ALLOWED", "DENIED", "RATE_LIMITED")


def _sql_array(values) -> str:
    return "'[" + ",".join(f'"{v}"' for v in values) + "]'::jsonb"


def _id():
    return Column(UUID(as_uuid=True), primary_key=True, default=generate_uuid, server_default=text("gen_random_uuid()"))


def _created():
    return Column(DateTime(timezone=True), default=utc_now, nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class AgentGrant(Base):
    __tablename__ = "agent_grants"

    id = _id()
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    label = Column(String(80), nullable=False)
    agent_kind = Column(String(20), nullable=False)
    scopes = Column(JSONB, nullable=False)
    sections = Column(JSONB, nullable=False)
    token_sha256 = Column(CHAR(64), nullable=False)
    created_at = _created()
    expires_at = Column(DateTime(timezone=True), nullable=False)
    last_used_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("token_sha256", name="uq_agent_grant_token"),
        CheckConstraint("token_sha256 ~ '^[0-9a-f]{64}$'", name="ck_agent_grant_token"),
        CheckConstraint("agent_kind IN (" + ", ".join(f"'{k}'" for k in AGENT_KINDS) + ")", name="ck_agent_grant_kind"),
        CheckConstraint("length(btrim(label)) > 0", name="ck_agent_grant_label"),
        CheckConstraint(
            "jsonb_typeof(scopes) = 'array' AND jsonb_array_length(scopes) > 0 AND scopes <@ " + _sql_array(AGENT_SCOPES),
            name="ck_agent_grant_scopes",
        ),
        CheckConstraint(
            "jsonb_typeof(sections) = 'array' AND sections <@ " + _sql_array(CONTEXT_SECTIONS),
            name="ck_agent_grant_sections",
        ),
        CheckConstraint("expires_at > created_at AND expires_at <= created_at + interval '31 days'",
                        name="ck_agent_grant_expiry"),
        Index("idx_agent_grants_user", "user_id"),
    )


class AgentAccessEvent(Base):
    """Append-only audit record (enforced by trigger in the migration)."""

    __tablename__ = "agent_access_events"

    id = _id()
    grant_id = Column(UUID(as_uuid=True), ForeignKey("agent_grants.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    action = Column(String(60), nullable=False)
    outcome = Column(String(20), nullable=False)
    detail = Column(String(200), nullable=True)
    created_at = _created()

    __table_args__ = (
        CheckConstraint("outcome IN (" + ", ".join(f"'{o}'" for o in ACCESS_OUTCOMES) + ")", name="ck_agent_event_outcome"),
        Index("idx_agent_access_events_grant_time", "grant_id", "created_at"),
        Index("idx_agent_access_events_user_time", "user_id", "created_at"),
    )


class ApplicationDraft(Base):
    """An immutable, content-addressed draft for one job and one source resume version."""

    __tablename__ = "application_drafts"

    id = _id()
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    job_id = Column(UUID(as_uuid=True), ForeignKey("normalized_jobs.id", ondelete="CASCADE"), nullable=False)
    resume_version_id = Column(UUID(as_uuid=True), ForeignKey("resume_versions.id", ondelete="CASCADE"), nullable=False)
    grant_id = Column(UUID(as_uuid=True), ForeignKey("agent_grants.id", ondelete="SET NULL"), nullable=True)
    source = Column(String(10), nullable=False)
    engine_version = Column(String(40), nullable=False)
    readiness = Column(String(20), nullable=False)
    factbook_sha256 = Column(CHAR(64), nullable=False)
    job_sha256 = Column(CHAR(64), nullable=False)
    content_sha256 = Column(CHAR(64), nullable=False)
    payload = Column(JSONB, nullable=False)
    created_at = _created()

    __table_args__ = (
        UniqueConstraint("user_id", "job_id", "resume_version_id", "content_sha256", name="uq_application_draft_content"),
        CheckConstraint("source IN ('SYSTEM', 'AGENT')", name="ck_application_draft_source"),
        CheckConstraint("readiness IN ('READY_FOR_REVIEW', 'NEEDS_HUMAN')", name="ck_application_draft_readiness"),
        CheckConstraint("content_sha256 ~ '^[0-9a-f]{64}$'", name="ck_application_draft_hash"),
        Index("idx_application_drafts_user_job", "user_id", "job_id", "created_at"),
    )


__all__ = ["AgentGrant", "AgentAccessEvent", "ApplicationDraft"]
