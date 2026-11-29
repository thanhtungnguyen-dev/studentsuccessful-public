"""Require positive undergraduate evidence without broadening hidden jobs.

Revision ID: f5c28d91a0e7
Revises: b6c14ac7a9d0

Data-only, bounded keyset migration. Existing descriptions, identities, source
history, applications and OAuth identities remain intact. Missing qualification
proof hides a previously eligible job; later official collection can reverify it.
"""

from types import SimpleNamespace

import sqlalchemy as sa
from alembic import context, op

revision = "f5c28d91a0e7"
down_revision = "b6c14ac7a9d0"
branch_labels = None
depends_on = None

V5 = "canada-undergrad-2027-v5"
V4 = "canada-undergrad-2027-v4"


def upgrade():
    if context.is_offline_mode():
        # SQL-only deployments cannot execute the Python evidence policy.
        # Quarantine rather than preserving an unproved publication claim.
        op.execute(f"UPDATE normalized_jobs SET scope_eligible=false, "
                   f"scope_reason='REVERIFY_REQUIRED', scope_policy_version='{V5}' "
                   f"WHERE scope_eligible IS TRUE")
        op.execute(f"UPDATE normalized_jobs SET scope_eligible=false, "
                   f"scope_reason=CASE WHEN scope_reason='accepted' OR scope_reason IS NULL "
                   f"THEN 'REVERIFY_REQUIRED' ELSE scope_reason END, scope_policy_version='{V5}' "
                   f"WHERE scope_policy_version IS DISTINCT FROM '{V5}'")
        return

    from backend.app.ingestion.eligibility_v5 import POLICY_VERSION, evaluate

    assert POLICY_VERSION == V5
    bind = op.get_bind()
    cursor = None
    while True:
        rows = bind.execute(sa.text("""
            SELECT j.id, j.scope_eligible, j.scope_reason, j.lifecycle,
                   o.id AS official_observation_id, o.title, o.description,
                   o.employment_type, o.career_level, o.fact_projection
            FROM normalized_jobs j
            LEFT JOIN LATERAL (
                SELECT source.* FROM job_source_observations source
                WHERE source.canonical_job_id=j.id
                  AND source.source_authority IN ('OFFICIAL_COMPANY', 'OFFICIAL_ATS')
                  AND source.explicitly_closed IS FALSE
                  AND source.consecutive_absent_successes=0
                ORDER BY source.last_verified_at DESC,
                         source.source_updated_at DESC NULLS LAST,
                         CASE source.source_authority WHEN 'OFFICIAL_COMPANY' THEN 0 ELSE 1 END,
                         source.id ASC
                LIMIT 1
            ) o ON TRUE
            WHERE (CAST(:cursor AS uuid) IS NULL OR j.id>CAST(:cursor AS uuid))
            ORDER BY j.id LIMIT 200
        """), {"cursor": str(cursor) if cursor else None}).mappings().all()
        if not rows:
            break
        for row in rows:
            if row["scope_eligible"] is True:
                if row["lifecycle"] == "CLOSED":
                    eligible, reason = False, "CLOSED_LISTING"
                elif row["official_observation_id"] is None:
                    # Resolved presentation may contain old/AI/aggregator facts.
                    # It cannot establish current official publication evidence.
                    eligible, reason = False, "REVERIFY_REQUIRED"
                else:
                    projection = row["fact_projection"] or {}
                    metadata = projection.get("metadata") or {}
                    locations = projection.get("locations") or ()
                    if not isinstance(locations, (list, tuple)) or any(
                        not isinstance(value, str) for value in locations
                    ):
                        locations = ()
                    decision = evaluate(SimpleNamespace(
                        title=row["title"], role="Unspecified", locations=tuple(locations),
                        employment_type=row["employment_type"], career_level=row["career_level"],
                        description=row["description"], term_evidence=metadata.get("term"),
                        duration=metadata.get("duration"),
                        qualification_evidence=metadata.get("graduation_eligibility"),
                        eligibility_requirements=projection.get("eligibility") or (),
                        source_status="OPEN",
                    ))
                    eligible, reason = decision.eligible, decision.reason
            else:
                # Do not promote hidden/null rows even when their text qualifies.
                # A false flag paired with accepted is inconsistent, not proof.
                eligible = False
                reason = row["scope_reason"]
                if not reason or reason == "accepted":
                    reason = "REVERIFY_REQUIRED"
            bind.execute(sa.text("""
                UPDATE normalized_jobs
                SET scope_eligible=:eligible, scope_reason=:reason, scope_policy_version=:policy
                WHERE id=:id
            """), {"eligible": eligible, "reason": reason[:50], "policy": V5, "id": row["id"]})
        cursor = rows[-1]["id"]


def downgrade():
    # Rolling back the code must not restore rejected jobs or erase their cause.
    op.execute(f"UPDATE normalized_jobs SET scope_policy_version='{V4}' "
               f"WHERE scope_policy_version='{V5}'")
