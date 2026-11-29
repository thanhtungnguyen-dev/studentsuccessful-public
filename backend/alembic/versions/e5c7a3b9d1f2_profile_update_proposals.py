"""Profile updates proposed by an outside AI, pending the owner's decision.

Revision ID: e5c7a3b9d1f2
Revises: d6a2f9c4e1b8

Purely additive: one new table. No existing row is read or changed; downgrade drops it.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "e5c7a3b9d1f2"
down_revision = "d6a2f9c4e1b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "profile_update_proposals",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("source_agent", sa.String(length=20), nullable=False),
        sa.Column("source_ref", sa.String(length=300), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("payload_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("status", sa.String(length=20), server_default=sa.text("'PENDING'"), nullable=False),
        sa.Column("error", sa.String(length=300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('PROFILE', 'EDUCATION', 'EMPLOYMENT', 'PROJECT', 'SKILLS')", name="ck_profile_proposal_kind"),
        sa.CheckConstraint("status IN ('PENDING', 'ACCEPTED', 'REJECTED', 'FAILED')", name="ck_profile_proposal_status"),
        sa.CheckConstraint("payload_sha256 ~ '^[0-9a-f]{64}$'", name="ck_profile_proposal_hash"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "payload_sha256", name="uq_profile_proposal_payload"),
    )
    op.create_index("idx_profile_proposals_user_status", "profile_update_proposals", ["user_id", "status", "created_at"])


def downgrade() -> None:
    op.drop_index("idx_profile_proposals_user_status", table_name="profile_update_proposals")
    op.drop_table("profile_update_proposals")
