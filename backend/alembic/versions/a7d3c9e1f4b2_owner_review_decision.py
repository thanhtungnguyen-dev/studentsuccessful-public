"""Owner decision on a Needs review posting (approve to continue, or dismiss).

Revision ID: a7d3c9e1f4b2
Revises: e5c7a3b9d1f2

Adds two nullable columns; existing rows are unchanged.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a7d3c9e1f4b2"
down_revision: str | Sequence[str] | None = "e5c7a3b9d1f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("discovery_review_items", sa.Column("owner_decision", sa.String(length=20), nullable=True))
    op.add_column("discovery_review_items", sa.Column("owner_decided_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        "ck_discovery_review_owner_decision", "discovery_review_items",
        "owner_decision IS NULL OR owner_decision IN ('APPROVE', 'DISMISS')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_discovery_review_owner_decision", "discovery_review_items", type_="check")
    op.drop_column("discovery_review_items", "owner_decided_at")
    op.drop_column("discovery_review_items", "owner_decision")
