"""Require fresh official proof and bound collection evidence storage.

Revision ID: 7af64b9c12d0
Revises: f5c28d91a0e7

Additive, bounded keyset migration with immutable v6 interpretation. Existing descriptions, identities, source
history, applications and OAuth identities remain intact. Missing qualification
proof hides a previously eligible job; later official collection can reverify it.
"""

from types import SimpleNamespace

import sqlalchemy as sa
from alembic import context, op

revision = "7af64b9c12d0"
down_revision = "f5c28d91a0e7"
branch_labels = None
depends_on = None

CURRENT = "canada-undergrad-2027-v6"
PREVIOUS = "canada-undergrad-2027-v5"


def upgrade():
    op.add_column("normalized_jobs", sa.Column("scope_verified_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("normalized_jobs", sa.Column("scope_application_deadline_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_normalized_jobs_scope_verified_at", "normalized_jobs", ["scope_verified_at"])
    op.add_column("source_fetch_evidence", sa.Column("byte_size", sa.BigInteger(), nullable=True))
    op.execute("UPDATE source_fetch_evidence SET byte_size=octet_length(pages::text)")
    op.add_column("live_source_states", sa.Column("complete_listing_validator", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("job_source_observations", sa.Column("provider_job_identity", sa.String(255), nullable=True))
    op.create_index("ix_job_source_observations_provider_job_identity", "job_source_observations", ["provider_job_identity"])
    if context.is_offline_mode():
        # SQL-only deployments cannot execute the Python evidence policy.
        # Quarantine rather than preserving an unproved publication claim.
        op.execute(f"UPDATE normalized_jobs SET scope_eligible=false, "
                   f"scope_reason='REVERIFY_REQUIRED', scope_policy_version='{CURRENT}', canonical_updated_at=CURRENT_TIMESTAMP "
                   f"WHERE scope_eligible IS TRUE")
        op.execute(f"UPDATE normalized_jobs SET scope_eligible=false, "
                   f"scope_reason=CASE WHEN scope_reason='accepted' OR scope_reason IS NULL "
                   f"THEN 'REVERIFY_REQUIRED' ELSE scope_reason END, scope_policy_version='{CURRENT}', canonical_updated_at=CURRENT_TIMESTAMP "
                   f"WHERE scope_policy_version IS DISTINCT FROM '{CURRENT}'")
        return

    from backend.app.ingestion.deadlines_v1 import deadline_upper_bound
    from backend.app.ingestion.eligibility_v6 import POLICY_VERSION, evaluate

    assert POLICY_VERSION == CURRENT
    bind = op.get_bind()
    cursor = None
    while True:
        rows = bind.execute(sa.text("""
            SELECT j.id, j.scope_eligible, j.scope_reason, j.lifecycle,
                   o.id AS official_observation_id, o.title, o.description,
                   o.employment_type, o.career_level, o.fact_projection, o.last_verified_at AS proof_at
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
            projection = row["fact_projection"] if isinstance(row["fact_projection"], dict) else {}
            metadata = projection.get("metadata") if isinstance(projection.get("metadata"), dict) else {}
            deadline = deadline_upper_bound(metadata.get("deadline"))
            if row["scope_eligible"] is True:
                if row["lifecycle"] == "CLOSED":
                    eligible, reason = False, "CLOSED_LISTING"
                elif row["official_observation_id"] is None:
                    # Resolved presentation may contain old/AI/aggregator facts.
                    # It cannot establish current official publication evidence.
                    eligible, reason = False, "REVERIFY_REQUIRED"
                else:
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
            # Legacy observations predate the visible-HTML fix and do not prove
            # that qualifications came from visible official content. Preserve
            # history, but require a genuine post-release collection to publish.
            bind.execute(sa.text("""
                UPDATE normalized_jobs
                SET scope_eligible=:eligible, scope_reason=:reason, scope_policy_version=:policy,
                    scope_verified_at=:proof_at, scope_application_deadline_at=:deadline,
                    canonical_updated_at=CURRENT_TIMESTAMP
                WHERE id=:id
            """), {"eligible": eligible, "reason": reason[:50], "policy": CURRENT, "id": row["id"], "proof_at": None, "deadline": deadline})
        cursor = rows[-1]["id"]


def downgrade():
    # Rolling back the code must not restore rejected jobs or erase their cause.
    op.execute(f"UPDATE normalized_jobs SET scope_eligible=false, scope_reason='REVERIFY_REQUIRED', "
               f"canonical_updated_at=CURRENT_TIMESTAMP WHERE scope_policy_version='{CURRENT}' AND scope_eligible IS TRUE")
    op.execute(f"UPDATE normalized_jobs SET scope_policy_version='{PREVIOUS}', canonical_updated_at=CURRENT_TIMESTAMP "
               f"WHERE scope_policy_version='{CURRENT}'")

    op.drop_index("ix_job_source_observations_provider_job_identity", table_name="job_source_observations")
    op.drop_column("job_source_observations", "provider_job_identity")
    op.drop_column("live_source_states", "complete_listing_validator")
    op.drop_column("source_fetch_evidence", "byte_size")
    op.drop_index("ix_normalized_jobs_scope_verified_at", table_name="normalized_jobs")
    op.drop_column("normalized_jobs", "scope_application_deadline_at")
    op.drop_column("normalized_jobs", "scope_verified_at")
