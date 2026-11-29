"""Owner-revocable AI agent grants, append-only access audit, grounded application drafts.

Revision ID: c3e8a1f5d7b9
Revises: 7af64b9c12d0

Purely additive: three new tables and one trigger. No existing row is read or changed,
so it can be applied right after v6 and is fully reversible by downgrade.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c3e8a1f5d7b9"
down_revision = "7af64b9c12d0"
branch_labels = None
depends_on = None

def _jsonb(values) -> str:
    return "'[" + ",".join(f'"{v}"' for v in values) + "]'::jsonb"


SCOPES = _jsonb(("candidate:read", "applications:read", "applications:prepare"))
SECTIONS = _jsonb((
    "identity", "contact", "education", "employment", "projects", "skills",
    "resume_evidence", "work_authorization", "preferences", "answers", "sensitive_answers",
))

_AUDIT_FUNCTION = """
CREATE OR REPLACE FUNCTION reject_agent_access_event_update() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'agent access events are append-only'
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$ LANGUAGE plpgsql
"""


def _id():
    return sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False)


def _created():
    return sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "agent_grants",
        _id(),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("label", sa.String(length=80), nullable=False),
        sa.Column("agent_kind", sa.String(length=20), nullable=False),
        sa.Column("scopes", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("sections", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("token_sha256", sa.CHAR(length=64), nullable=False),
        _created(),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("token_sha256 ~ '^[0-9a-f]{64}$'", name="ck_agent_grant_token"),
        sa.CheckConstraint("agent_kind IN ('CLAUDE', 'CHATGPT', 'GEMINI', 'ANTIGRAVITY', 'OTHER')",
                           name="ck_agent_grant_kind"),
        sa.CheckConstraint("length(btrim(label)) > 0", name="ck_agent_grant_label"),
        sa.CheckConstraint(
            f"jsonb_typeof(scopes) = 'array' AND jsonb_array_length(scopes) > 0 AND scopes <@ {SCOPES}",
            name="ck_agent_grant_scopes",
        ),
        sa.CheckConstraint(f"jsonb_typeof(sections) = 'array' AND sections <@ {SECTIONS}",
                           name="ck_agent_grant_sections"),
        sa.CheckConstraint("expires_at > created_at AND expires_at <= created_at + interval '31 days'",
                           name="ck_agent_grant_expiry"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_sha256", name="uq_agent_grant_token"),
    )
    op.create_index("idx_agent_grants_user", "agent_grants", ["user_id"])

    op.create_table(
        "agent_access_events",
        _id(),
        sa.Column("grant_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("action", sa.String(length=60), nullable=False),
        sa.Column("outcome", sa.String(length=20), nullable=False),
        sa.Column("detail", sa.String(length=200), nullable=True),
        _created(),
        sa.CheckConstraint("outcome IN ('ALLOWED', 'DENIED', 'RATE_LIMITED')", name="ck_agent_event_outcome"),
        sa.ForeignKeyConstraint(["grant_id"], ["agent_grants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_agent_access_events_grant_time", "agent_access_events", ["grant_id", "created_at"])
    op.create_index("idx_agent_access_events_user_time", "agent_access_events", ["user_id", "created_at"])
    op.execute(_AUDIT_FUNCTION)
    # UPDATE is refused; rows disappear only by FK cascade when the owner account is deleted.
    op.execute(
        "CREATE TRIGGER agent_access_events_append_only BEFORE UPDATE ON agent_access_events "
        "FOR EACH ROW EXECUTE FUNCTION reject_agent_access_event_update()"
    )

    op.create_table(
        "application_drafts",
        _id(),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=False),
        sa.Column("resume_version_id", sa.UUID(), nullable=False),
        sa.Column("grant_id", sa.UUID(), nullable=True),
        sa.Column("source", sa.String(length=10), nullable=False),
        sa.Column("engine_version", sa.String(length=40), nullable=False),
        sa.Column("readiness", sa.String(length=20), nullable=False),
        sa.Column("factbook_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("job_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("content_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        _created(),
        sa.CheckConstraint("source IN ('SYSTEM', 'AGENT')", name="ck_application_draft_source"),
        sa.CheckConstraint("readiness IN ('READY_FOR_REVIEW', 'NEEDS_HUMAN')", name="ck_application_draft_readiness"),
        sa.CheckConstraint("content_sha256 ~ '^[0-9a-f]{64}$'", name="ck_application_draft_hash"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["job_id"], ["normalized_jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["resume_version_id"], ["resume_versions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["grant_id"], ["agent_grants.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "job_id", "resume_version_id", "content_sha256",
                            name="uq_application_draft_content"),
    )
    op.create_index("idx_application_drafts_user_job", "application_drafts", ["user_id", "job_id", "created_at"])
    # Link a queued application to the prepared package it uses (cover letter + reviewed answers).
    op.add_column("application_automation_jobs", sa.Column("application_draft_id", sa.UUID(), nullable=True))
    op.create_foreign_key("fk_automation_job_application_draft", "application_automation_jobs", "application_drafts",
                          ["application_draft_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    op.drop_constraint("fk_automation_job_application_draft", "application_automation_jobs", type_="foreignkey")
    op.drop_column("application_automation_jobs", "application_draft_id")
    op.drop_index("idx_application_drafts_user_job", table_name="application_drafts")
    op.drop_table("application_drafts")
    op.execute("DROP TRIGGER IF EXISTS agent_access_events_append_only ON agent_access_events")
    op.execute("DROP FUNCTION IF EXISTS reject_agent_access_event_update()")
    op.drop_index("idx_agent_access_events_user_time", table_name="agent_access_events")
    op.drop_index("idx_agent_access_events_grant_time", table_name="agent_access_events")
    op.drop_table("agent_access_events")
    op.drop_index("idx_agent_grants_user", table_name="agent_grants")
    op.drop_table("agent_grants")
