"""Add application automation queue, attempts, per-application answers and ledger.

Also extends the existing (previously unused) application_answers table into the
reusable answer bank.

Revision ID: b8d4e2f6a9c1
Revises: a3f7c1d9e5b2
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b8d4e2f6a9c1"
down_revision = "a3f7c1d9e5b2"
branch_labels = None
depends_on = None

_LEDGER_FUNCTION = """
CREATE OR REPLACE FUNCTION reject_automation_event_update() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'application automation events are append-only'
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$ LANGUAGE plpgsql
"""


def upgrade() -> None:
    op.create_table('automation_worker_tokens',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('token_sha256', sa.CHAR(length=64), nullable=False),
    sa.Column('label', sa.String(length=80), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("token_sha256 ~ '^[0-9a-f]{64}$'", name='ck_automation_worker_token_hash'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('token_sha256', name='uq_automation_worker_token_hash')
    )
    op.create_index('idx_automation_worker_tokens_user', 'automation_worker_tokens', ['user_id'], unique=False)
    op.create_table('application_automation_jobs',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('job_id', sa.UUID(), nullable=False),
    sa.Column('tailored_revision_id', sa.UUID(), nullable=True),
    sa.Column('application_id', sa.UUID(), nullable=True),
    sa.Column('application_url', sa.String(length=2000), nullable=False),
    sa.Column('canonical_url', sa.String(length=2000), nullable=False),
    sa.Column('portal', sa.String(length=20), nullable=False),
    sa.Column('site_policy', sa.String(length=30), nullable=False),
    sa.Column('mode', sa.String(length=30), nullable=False),
    sa.Column('status', sa.String(length=30), nullable=False),
    sa.Column('status_reason', sa.String(length=500), nullable=True),
    sa.Column('approved_plan_sha256', sa.CHAR(length=64), nullable=True),
    sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('lease_token_id', sa.UUID(), nullable=True),
    sa.Column('lease_expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('attempt_count', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.CheckConstraint("(approved_plan_sha256 IS NULL AND approved_at IS NULL) OR (approved_plan_sha256 ~ '^[0-9a-f]{64}$' AND approved_at IS NOT NULL)", name='ck_automation_job_approval'),
    sa.CheckConstraint("mode IN ('DRY_RUN', 'ASSISTED', 'AUTO_SUBMIT_APPROVED', 'PREPARE_ONLY')", name='ck_automation_job_mode'),
    sa.CheckConstraint("portal IN ('GREENHOUSE', 'LEVER', 'ASHBY', 'GENERIC')", name='ck_automation_job_portal'),
    sa.CheckConstraint("site_policy IN ('AUTOMATION_ALLOWED', 'PREPARE_ONLY', 'PROHIBITED')", name='ck_automation_job_site_policy'),
    sa.CheckConstraint("status IN ('DISCOVERED', 'ELIGIBILITY_REVIEW', 'TAILORING', 'ATS_CHECKED', 'READY_TO_APPLY', 'FILLING', 'NEEDS_HUMAN', 'AWAITING_APPROVAL', 'SUBMITTING', 'SUBMISSION_UNVERIFIED', 'SUBMITTED_CONFIRMED', 'FAILED', 'SKIPPED')", name='ck_automation_job_status'),
    sa.CheckConstraint('attempt_count >= 0', name='ck_automation_job_attempt_count'),
    sa.ForeignKeyConstraint(['application_id'], ['applications.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['job_id'], ['normalized_jobs.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['tailored_revision_id'], ['tailored_resume_revisions.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'canonical_url', name='uq_automation_job_user_url')
    )
    op.create_index('idx_automation_jobs_user_status', 'application_automation_jobs', ['user_id', 'status'], unique=False)
    op.create_index('idx_automation_jobs_user_updated', 'application_automation_jobs', ['user_id', 'updated_at'], unique=False)
    op.create_table('application_attempts',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('automation_job_id', sa.UUID(), nullable=False),
    sa.Column('attempt_number', sa.Integer(), nullable=False),
    sa.Column('idempotency_key', sa.CHAR(length=64), nullable=False),
    sa.Column('status', sa.String(length=30), nullable=False),
    sa.Column('detected_fields', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('fill_plan', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('plan_sha256', sa.CHAR(length=64), nullable=True),
    sa.Column('signals', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('page_url', sa.String(length=2000), nullable=True),
    sa.Column('screenshot_keys', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('submit_permitted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('submit_clicked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('confirmation', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('error', sa.String(length=500), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status <> 'SUBMITTED_CONFIRMED' OR (confirmation IS NOT NULL AND submit_clicked_at IS NOT NULL)", name='ck_application_attempt_confirmation_evidence'),
    sa.CheckConstraint("status IN ('FILLING', 'PAUSED', 'AWAITING_APPROVAL', 'SUBMIT_PERMITTED', 'SUBMITTED_CONFIRMED', 'SUBMISSION_UNVERIFIED', 'FAILED', 'ABANDONED')", name='ck_application_attempt_status'),
    sa.CheckConstraint('attempt_number > 0', name='ck_application_attempt_number'),
    sa.ForeignKeyConstraint(['automation_job_id'], ['application_automation_jobs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('automation_job_id', 'attempt_number', name='uq_application_attempt_number'),
    sa.UniqueConstraint('idempotency_key', name='uq_application_attempt_idempotency')
    )
    op.create_index('idx_application_attempts_job', 'application_attempts', ['automation_job_id'], unique=False)
    op.create_index('uq_application_attempt_single_submission', 'application_attempts', ['automation_job_id'], unique=True, postgresql_where=sa.text("status IN ('SUBMIT_PERMITTED', 'SUBMITTED_CONFIRMED', 'SUBMISSION_UNVERIFIED')"))
    op.create_table('application_automation_events',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('automation_job_id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('event_type', sa.String(length=40), nullable=False),
    sa.Column('from_status', sa.String(length=30), nullable=True),
    sa.Column('to_status', sa.String(length=30), nullable=True),
    sa.Column('actor', sa.String(length=20), nullable=False),
    sa.Column('detail', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.CheckConstraint("actor IN ('USER', 'WORKER', 'SYSTEM')", name='ck_automation_event_actor'),
    sa.ForeignKeyConstraint(['automation_job_id'], ['application_automation_jobs.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_automation_events_job_created', 'application_automation_events', ['automation_job_id', 'created_at'], unique=False)
    op.create_table('application_question_answers',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('automation_job_id', sa.UUID(), nullable=False),
    sa.Column('fingerprint', sa.String(length=100), nullable=False),
    sa.Column('question_text', sa.Text(), nullable=False),
    sa.Column('field_type', sa.String(length=20), nullable=False),
    sa.Column('options', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('required', sa.Boolean(), server_default=sa.text('FALSE'), nullable=False),
    sa.Column('kind', sa.String(length=40), nullable=False),
    sa.Column('risk_level', sa.String(length=10), nullable=False),
    sa.Column('answer_value', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.CheckConstraint("risk_level IN ('LOW', 'REVIEW', 'SENSITIVE')", name='ck_application_question_risk'),
    sa.CheckConstraint('answer_value IS NULL OR char_length(answer_value) <= 10000', name='ck_application_question_answer_size'),
    sa.ForeignKeyConstraint(['automation_job_id'], ['application_automation_jobs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('automation_job_id', 'fingerprint', name='uq_application_question_fingerprint')
    )
    op.create_index('idx_application_questions_job', 'application_question_answers', ['automation_job_id'], unique=False)
    op.add_column('application_answers', sa.Column('risk_level', sa.String(length=10), server_default=sa.text("'REVIEW'"), nullable=False))
    op.add_column('application_answers', sa.Column('source', sa.String(length=30), server_default=sa.text("'USER'"), nullable=False))
    op.add_column('application_answers', sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint("ck_app_answer_risk_level", "application_answers", "risk_level IN ('LOW', 'REVIEW', 'SENSITIVE')")
    op.create_check_constraint("ck_app_answer_source", "application_answers", "source IN ('USER', 'APPLICATION')")
    op.create_check_constraint(
        "ck_app_answer_value_size", "application_answers", "char_length(btrim(answer_value)) BETWEEN 1 AND 10000"
    )
    op.execute(_LEDGER_FUNCTION)
    op.execute(
        "CREATE TRIGGER trg_automation_events_append_only BEFORE UPDATE ON application_automation_events "
        "FOR EACH ROW EXECUTE FUNCTION reject_automation_event_update()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_automation_events_append_only ON application_automation_events")
    op.execute("DROP FUNCTION IF EXISTS reject_automation_event_update()")
    op.drop_constraint("ck_app_answer_value_size", "application_answers", type_="check")
    op.drop_constraint("ck_app_answer_source", "application_answers", type_="check")
    op.drop_constraint("ck_app_answer_risk_level", "application_answers", type_="check")
    op.drop_column('application_answers', 'expires_at')
    op.drop_column('application_answers', 'source')
    op.drop_column('application_answers', 'risk_level')
    op.drop_index('idx_application_questions_job', table_name='application_question_answers')
    op.drop_table('application_question_answers')
    op.drop_index('idx_automation_events_job_created', table_name='application_automation_events')
    op.drop_table('application_automation_events')
    op.drop_index('uq_application_attempt_single_submission', table_name='application_attempts', postgresql_where=sa.text("status IN ('SUBMIT_PERMITTED', 'SUBMITTED_CONFIRMED', 'SUBMISSION_UNVERIFIED')"))
    op.drop_index('idx_application_attempts_job', table_name='application_attempts')
    op.drop_table('application_attempts')
    op.drop_index('idx_automation_jobs_user_updated', table_name='application_automation_jobs')
    op.drop_index('idx_automation_jobs_user_status', table_name='application_automation_jobs')
    op.drop_table('application_automation_jobs')
    op.drop_index('idx_automation_worker_tokens_user', table_name='automation_worker_tokens')
    op.drop_table('automation_worker_tokens')
