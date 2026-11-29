"""Support bounded public Workday source-family collection.

Revision ID: f07c6b2e8a90
Revises: 4bbbe88e7e56

Only broadens an existing CHECK constraint; does not rewrite source or job data.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f07c6b2e8a90"
down_revision: str | Sequence[str] | None = "4bbbe88e7e56"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_FAMILIES = (
    "'greenhouse', 'lever', 'ashby', 'smartrecruiters', 'rss', "
    "'recruitee', 'personio', 'jsonld', 'workable', 'teamtailor', 'workday'"
)


def upgrade() -> None:
    op.drop_constraint(
        "ck_live_source_state_family", "live_source_states", type_="check"
    )
    op.create_check_constraint(
        "ck_live_source_state_family", "live_source_states",
        f"source_family IN ({_FAMILIES})",
    )


def downgrade() -> None:
    # Downgrading with Workday state rows would otherwise corrupt state.
    bind = op.get_bind()
    has_workday = bind.execute(
        sa.text(
            "SELECT 1 FROM live_source_states WHERE source_family = 'workday' LIMIT 1"
        )
    ).first()
    if has_workday:
        raise RuntimeError("Disable and archive Workday source states before downgrade")
    op.drop_constraint(
        "ck_live_source_state_family", "live_source_states", type_="check"
    )
    op.create_check_constraint(
        "ck_live_source_state_family", "live_source_states",
        "source_family IN ('greenhouse','lever','ashby','smartrecruiters',"
        "'rss','recruitee','personio','jsonld','workable','teamtailor')",
    )
