"""Persist employer-ownership evidence and unsupported-portal records.

Revision ID: c4e8a2f6b1d3
Revises: a7c3e9f1d2b5

Configured sources are operator-attested. Every existing discovered source is
UNVERIFIED and disabled unless already enabled by an operator, in which case
that decision is recorded as OPERATOR_APPROVED rather than silently undone.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "c4e8a2f6b1d3"
down_revision = "a7c3e9f1d2b5"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("source_registry", sa.Column("ownership_status", sa.String(24), nullable=False,
                                               server_default=sa.text("'UNVERIFIED'")))
    op.add_column("source_registry", sa.Column("ownership_evidence", JSONB(), nullable=True))
    op.add_column("source_registry", sa.Column("ownership_checked_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE source_registry SET ownership_status='OPERATOR_CONFIGURED' WHERE origin='CONFIGURED'")
    op.execute("""UPDATE source_registry SET ownership_status='OPERATOR_APPROVED',
        ownership_evidence='{"status": "OPERATOR_APPROVED", "reasons": ["ENABLED_BEFORE_OWNERSHIP_TRACKING"]}'::jsonb
        WHERE origin='DISCOVERED' AND enabled""")
    op.create_check_constraint(
        "ck_source_registry_ownership_status", "source_registry",
        "ownership_status IN ('EMPLOYER_SITE_LINKED', 'UNVERIFIED', 'CONFLICT', 'OPERATOR_APPROVED', "
        "'OPERATOR_CONFIGURED', 'REJECTED')")
    op.create_check_constraint(
        "ck_source_registry_enabled_ownership", "source_registry",
        "NOT enabled OR origin = 'CONFIGURED' OR ownership_status IN ('EMPLOYER_SITE_LINKED', 'OPERATOR_APPROVED')")


    op.add_column("source_discovery_work", sa.Column("unsupported", JSONB(), nullable=True))
    op.add_column("source_discovery_work", sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True))
    op.drop_constraint("ck_discovery_state", "source_discovery_work")
    op.create_check_constraint("ck_discovery_state", "source_discovery_work",
                               "state IN ('PENDING', 'VERIFIED', 'UNKNOWN', 'FAILED', 'UNSUPPORTED')")


def downgrade():
    op.execute("UPDATE source_discovery_work SET state='UNKNOWN' WHERE state='UNSUPPORTED'")
    op.drop_constraint("ck_discovery_state", "source_discovery_work")
    op.create_check_constraint("ck_discovery_state", "source_discovery_work",
                               "state IN ('PENDING', 'VERIFIED', 'UNKNOWN', 'FAILED')")
    op.drop_column("source_discovery_work", "checked_at")
    op.drop_column("source_discovery_work", "unsupported")
    op.drop_constraint("ck_source_registry_enabled_ownership", "source_registry")
    op.drop_constraint("ck_source_registry_ownership_status", "source_registry")
    op.drop_column("source_registry", "ownership_checked_at")
    op.drop_column("source_registry", "ownership_evidence")
    op.drop_column("source_registry", "ownership_status")
