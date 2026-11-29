"""Preserve exact submitted artifacts and explicit, mailbox-scoped history.

Revision ID: d6e8f0a2b4c6
Revises: c5a9d3e7f1b4
"""
import sqlalchemy as sa
from alembic import context, op

revision = "d6e8f0a2b4c6"
down_revision = "c5a9d3e7f1b4"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("normalized_jobs", sa.Column("hours_type", sa.String(30), nullable=False, server_default="UNSPECIFIED"))
    op.add_column("normalized_jobs", sa.Column("scope_eligible", sa.Boolean(), nullable=True))
    op.add_column("normalized_jobs", sa.Column("scope_reason", sa.String(50), nullable=True))
    op.add_column("normalized_jobs", sa.Column("scope_policy_version", sa.String(40), nullable=True))
    if context.is_offline_mode():
        # SQL-only deployment cannot run the frozen Python classifier. Keep
        # legacy rows quarantined until an official collector refresh verifies
        # them; never silently broaden scope in an offline migration.
        op.execute("UPDATE normalized_jobs SET scope_eligible=false, scope_reason='REVERIFY_REQUIRED', scope_policy_version='canada-student-v3'")
    else:
        # Bounded keyset backfill. Out-of-scope jobs are hidden, not deleted;
        # existing Applications and source identities remain untouched.
        from types import SimpleNamespace

        from backend.app.ingestion.scope_v3 import POLICY_VERSION, classify_job
        bind = op.get_bind()
        cursor = None
        while True:
            rows = bind.execute(sa.text("""SELECT j.id, j.title, j.employment_type, j.career_level,
                j.description, r.name AS role, COALESCE((SELECT json_agg(l.location_raw)
                FROM job_locations l WHERE l.job_id=j.id), '[]') AS locations
                FROM normalized_jobs j JOIN roles r ON r.id=j.role_id
                WHERE (CAST(:cursor AS uuid) IS NULL OR j.id > CAST(:cursor AS uuid)) ORDER BY j.id LIMIT 100"""), {"cursor": str(cursor) if cursor else None}).mappings().all()
            if not rows:
                break
            for row in rows:
                decision = classify_job(SimpleNamespace(**dict(row)))
                bind.execute(sa.text("UPDATE normalized_jobs SET scope_eligible=:accepted, scope_reason=:reason, scope_policy_version=:policy, hours_type=CASE WHEN employment_type IN ('FULL_TIME','PART_TIME') THEN employment_type ELSE hours_type END, employment_type=:relationship WHERE id=:id"),
                             {"accepted": decision.accepted, "relationship": decision.employment_type, "reason": decision.reason, "policy": POLICY_VERSION, "id": row["id"]})
            cursor = rows[-1]["id"]
    if not context.is_offline_mode():
        from backend.app.ingestion.identity_v3 import canonical_url_fingerprint
        cursor = None
        while True:
            rows = bind.execute(sa.text("""SELECT id, source_url, application_url FROM job_source_observations
                WHERE (CAST(:cursor AS uuid) IS NULL OR id > CAST(:cursor AS uuid)) ORDER BY id LIMIT 100"""),
                {"cursor": str(cursor) if cursor else None}).mappings().all()
            if not rows:
                break
            for row in rows:
                try:
                    source_hash = canonical_url_fingerprint(row["source_url"])
                    application_hash = canonical_url_fingerprint(row["application_url"])
                except ValueError:
                    continue  # Keep malformed historical evidence; do not guess.
                bind.execute(sa.text("""UPDATE job_source_observations SET source_url_fingerprint=:source,
                    application_url_fingerprint=:application WHERE id=:id"""),
                    {"source": source_hash, "application": application_hash, "id": row["id"]})
            cursor = rows[-1]["id"]
        # Preserve every identity and submitted reference. Ambiguous legacy
        # aliases are quarantined for review rather than auto-merged.
        op.execute("""UPDATE normalized_jobs SET scope_eligible=false, scope_reason='IDENTITY_CONFLICT'
            WHERE id IN (SELECT canonical_job_id FROM job_source_observations WHERE application_url_fingerprint IN
            (SELECT application_url_fingerprint FROM job_source_observations GROUP BY application_url_fingerprint
             HAVING count(DISTINCT canonical_job_id) > 1))""")
    op.add_column("applications", sa.Column("tailored_revision_id", sa.UUID(), nullable=True))
    op.add_column("applications", sa.Column("status_effective_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("applications", sa.Column("manual_status_at", sa.DateTime(timezone=True), nullable=True))
    # Preserve the existing projection across delayed mailbox imports. Legacy
    # writers did not record origin, so treat its latest transition as a
    # conservative human frontier rather than guessing email provenance.
    op.execute("""UPDATE applications a SET status_effective_at = COALESCE(
        (SELECT max(h.transitioned_at) FROM application_status_histories h WHERE h.application_id=a.id),
        a.applied_at, a.created_at), manual_status_at = CASE WHEN a.version > 1 OR a.current_status <> 'APPLIED'
        THEN COALESCE((SELECT max(h.transitioned_at) FROM application_status_histories h WHERE h.application_id=a.id), a.updated_at)
        ELSE NULL END""")
    op.create_foreign_key("applications_tailored_revision_id_fkey", "applications", "tailored_resume_revisions", ["tailored_revision_id"], ["id"], ondelete="RESTRICT")
    # Match owner, job and bytes. Unknown legacy references remain protected,
    # rather than pointing to a guessed latest revision.
    op.execute("""UPDATE applications a SET tailored_revision_id = j.tailored_revision_id
        FROM application_automation_jobs j JOIN tailored_resume_revisions r ON r.id = j.tailored_revision_id
        JOIN tailored_resume_runs t ON t.id = r.run_id
        WHERE j.application_id = a.id AND j.user_id = a.user_id AND t.user_id = a.user_id
        AND t.job_id = a.job_id AND r.pdf_sha256 = a.resume_hash_snapshot""")
    op.add_column("recruiting_mail_events", sa.Column("mailbox_scope", sa.String(200), server_default="manual", nullable=False))
    op.add_column("recruiting_mail_events", sa.Column("event_index", sa.Integer(), server_default="0", nullable=False))
    op.add_column("recruiting_mail_events", sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=True))
    op.drop_constraint("uq_mail_event_user_message", "recruiting_mail_events", type_="unique")
    op.create_unique_constraint("uq_mail_event_identity", "recruiting_mail_events", ["user_id", "mailbox_scope", "provider_message_key", "event_index"])
    op.create_check_constraint("ck_mail_event_index", "recruiting_mail_events", "event_index BETWEEN 0 AND 19")
    op.drop_constraint("ck_stage_event_stage", "application_stage_events", type_="check")
    op.create_check_constraint("ck_stage_event_stage", "application_stage_events", "stage IN ('APPLIED', 'OA', 'RECRUITER_SCREEN', 'INTERVIEW_UNKNOWN', 'R1', 'R2', 'R3_PLUS', 'OFFER', 'REJECTION', 'WITHDRAWAL')")
    op.drop_constraint("ck_stage_event_phase", "application_stage_events", type_="check")
    op.create_check_constraint("ck_stage_event_phase", "application_stage_events", "phase IS NULL OR phase IN ('INVITED', 'COMPLETED', 'RESCHEDULED', 'CANCELLED')")


def downgrade():
    # History cannot be silently collapsed to an older schema. Refuse downgrade
    # when new semantics are in use; preserve all records for forward repair.
    bind = op.get_bind()
    if bind.scalar(sa.text("SELECT EXISTS (SELECT 1 FROM application_stage_events WHERE stage = 'INTERVIEW_UNKNOWN' OR phase IN ('RESCHEDULED','CANCELLED'))")) or bind.scalar(sa.text("SELECT EXISTS (SELECT 1 FROM recruiting_mail_events GROUP BY user_id, provider_message_key HAVING count(*) > 1)")):
        raise RuntimeError("V3 history exists; use a forward repair instead of a lossy downgrade")
    op.drop_constraint("ck_stage_event_phase", "application_stage_events", type_="check")
    op.create_check_constraint("ck_stage_event_phase", "application_stage_events", "phase IS NULL OR phase IN ('INVITED', 'COMPLETED')")
    op.drop_constraint("ck_stage_event_stage", "application_stage_events", type_="check")
    op.create_check_constraint("ck_stage_event_stage", "application_stage_events", "stage IN ('APPLIED', 'OA', 'RECRUITER_SCREEN', 'R1', 'R2', 'R3_PLUS', 'OFFER', 'REJECTION', 'WITHDRAWAL')")
    op.drop_constraint("ck_mail_event_index", "recruiting_mail_events", type_="check")
    op.drop_constraint("uq_mail_event_identity", "recruiting_mail_events", type_="unique")
    op.create_unique_constraint("uq_mail_event_user_message", "recruiting_mail_events", ["user_id", "provider_message_key"])
    for column in ("occurred_at", "event_index", "mailbox_scope"):
        op.drop_column("recruiting_mail_events", column)
    for column in ("scope_policy_version", "scope_reason", "scope_eligible", "hours_type"):
        op.drop_column("normalized_jobs", column)
    op.drop_constraint("applications_tailored_revision_id_fkey", "applications", type_="foreignkey")
    for column in ("manual_status_at", "status_effective_at", "tailored_revision_id"):
        op.drop_column("applications", column)
