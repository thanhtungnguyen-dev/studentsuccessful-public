"""Reclassify canonical jobs with the shared undergraduate 2027+ policy.

Revision ID: a7c3e9f1d2b5
Revises: f07c6b2e8a90

Narrow-only data migration. A row stays published only if it was published
before AND the shared v4 policy confirms it from stored evidence. Rows that
were hidden stay hidden with their historical reason. Nothing is deleted;
observations, applications and identities are untouched.
"""
import sqlalchemy as sa
from alembic import context, op

revision = "a7c3e9f1d2b5"
down_revision = "f07c6b2e8a90"
branch_labels = None
depends_on = None

V4 = "canada-undergrad-2027-v4"
V3 = "canada-student-v3"


def upgrade():
    if context.is_offline_mode():
        # SQL-only deployments cannot run the Python policy: quarantine, never broaden.
        op.execute(f"UPDATE normalized_jobs SET scope_eligible=false, scope_reason='REVERIFY_REQUIRED', "
                   f"scope_policy_version='{V4}' WHERE scope_eligible IS TRUE")
        op.execute(f"UPDATE normalized_jobs SET scope_policy_version='{V4}', "
                   f"scope_reason=COALESCE(scope_reason, 'REVERIFY_REQUIRED'), scope_eligible=false "
                   f"WHERE scope_policy_version IS DISTINCT FROM '{V4}'")
        return
    from types import SimpleNamespace

    from backend.app.ingestion.eligibility_v4 import POLICY_VERSION, evaluate

    assert POLICY_VERSION == V4
    bind = op.get_bind()
    cursor = None
    while True:
        rows = bind.execute(sa.text("""
            SELECT j.id, j.title, j.employment_type, j.career_level, j.description, j.scope_eligible, j.scope_reason,
                   COALESCE((SELECT json_agg(l.location_raw) FROM job_locations l WHERE l.job_id = j.id), '[]') AS locations,
                   (SELECT o.fact_projection->'metadata'->>'term' FROM job_source_observations o
                     WHERE o.canonical_job_id = j.id AND o.fact_projection->'metadata'->>'term' IS NOT NULL
                     ORDER BY (o.id = j.canonical_source_observation_id) DESC, o.id LIMIT 1) AS term_evidence,
                   (SELECT o.fact_projection->'metadata'->>'duration' FROM job_source_observations o
                     WHERE o.canonical_job_id = j.id AND o.fact_projection->'metadata'->>'duration' IS NOT NULL
                     ORDER BY (o.id = j.canonical_source_observation_id) DESC, o.id LIMIT 1) AS duration
            FROM normalized_jobs j
            WHERE (CAST(:cursor AS uuid) IS NULL OR j.id > CAST(:cursor AS uuid))
            ORDER BY j.id LIMIT 200"""), {"cursor": str(cursor) if cursor else None}).mappings().all()
        if not rows:
            break
        for row in rows:
            if row["scope_eligible"] is True:
                decision = evaluate(SimpleNamespace(
                    title=row["title"], role="Unspecified", locations=tuple(row["locations"] or ()),
                    employment_type=row["employment_type"], career_level=row["career_level"],
                    description=row["description"], term_evidence=row["term_evidence"], duration=row["duration"],
                ))
                eligible, reason = decision.eligible, decision.reason
            else:
                eligible, reason = False, row["scope_reason"] or "REVERIFY_REQUIRED"
            bind.execute(sa.text("UPDATE normalized_jobs SET scope_eligible=:eligible, scope_reason=:reason, "
                                 "scope_policy_version=:policy WHERE id=:id"),
                         {"eligible": eligible, "reason": reason[:50], "policy": V4, "id": row["id"]})
        cursor = rows[-1]["id"]


def downgrade():
    # Keep the narrowed decisions; only the version label returns. Never re-broaden.
    op.execute(f"UPDATE normalized_jobs SET scope_policy_version='{V3}' WHERE scope_policy_version='{V4}'")
