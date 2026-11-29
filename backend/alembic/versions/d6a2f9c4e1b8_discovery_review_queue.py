"""Private discovery Needs Review queue for the in-app operator page.

Revision ID: d6a2f9c4e1b8
Revises: c3e8a1f5d7b9

Purely additive: one new table. No existing row is read or changed; downgrade drops it.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d6a2f9c4e1b8"
down_revision = "c3e8a1f5d7b9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "discovery_review_items",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("pipeline_job_key", sa.String(length=120), nullable=False),
        sa.Column("employer", sa.String(length=200), nullable=False),
        sa.Column("role", sa.String(length=300), nullable=False),
        sa.Column("locations", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("official_url", sa.String(length=2000), nullable=False),
        sa.Column("failure_reason", sa.String(length=100), nullable=False),
        sa.Column("missing_evidence", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("evidence_summary", sa.Text(), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("synced_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("official_url ~ '^https://'", name="ck_discovery_review_https"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("pipeline_job_key"),
    )
    op.create_index("idx_discovery_review_last_attempt", "discovery_review_items", ["last_attempt_at"])


def downgrade() -> None:
    op.drop_index("idx_discovery_review_last_attempt", table_name="discovery_review_items")
    op.drop_table("discovery_review_items")
