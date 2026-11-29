"""Add job-specific tailored resume runs and immutable generated revisions.

Revision ID: a3f7c1d9e5b2
Revises: e28f9a1b324c
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a3f7c1d9e5b2"
down_revision = "e28f9a1b324c"
branch_labels = None
depends_on = None

_IMMUTABLE_FUNCTION = """
CREATE OR REPLACE FUNCTION reject_tailored_resume_update() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'tailored resume runs and revisions are immutable'
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$ LANGUAGE plpgsql
"""


def upgrade() -> None:
    op.create_table('tailored_resume_runs',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('job_id', sa.UUID(), nullable=False),
    sa.Column('source_resume_version_id', sa.UUID(), nullable=False),
    sa.Column('source_resume_sha256', sa.CHAR(length=64), nullable=False),
    sa.Column('job_snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('job_snapshot_sha256', sa.CHAR(length=64), nullable=False),
    sa.Column('factbook_sha256', sa.CHAR(length=64), nullable=False),
    sa.Column('rubric_version', sa.String(length=40), nullable=False),
    sa.Column('template', sa.String(length=40), nullable=False),
    sa.Column('provider', sa.String(length=40), nullable=False),
    sa.Column('provider_model', sa.String(length=100), nullable=True),
    sa.Column('provider_fallback_reason', sa.String(length=300), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('stop_reason', sa.String(length=60), nullable=False),
    sa.Column('revision_count', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.CheckConstraint("job_snapshot_sha256 ~ '^[0-9a-f]{64}$' AND factbook_sha256 ~ '^[0-9a-f]{64}$' AND source_resume_sha256 ~ '^[0-9a-f]{64}$'", name='ck_tailored_resume_run_hashes'),
    sa.CheckConstraint("status IN ('READY', 'BLOCKED')", name='ck_tailored_resume_run_status'),
    sa.CheckConstraint('revision_count BETWEEN 1 AND 3', name='ck_tailored_resume_run_revision_count'),
    sa.ForeignKeyConstraint(['job_id'], ['normalized_jobs.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['source_resume_version_id'], ['resume_versions.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'job_id', 'source_resume_version_id', 'job_snapshot_sha256', 'factbook_sha256', 'rubric_version', 'provider', name='uq_tailored_resume_run_inputs')
    )
    op.create_index('idx_tailored_resume_runs_source_version', 'tailored_resume_runs', ['source_resume_version_id'], unique=False)
    op.create_index('idx_tailored_resume_runs_user_job', 'tailored_resume_runs', ['user_id', 'job_id'], unique=False)
    op.create_table('tailored_resume_revisions',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('run_id', sa.UUID(), nullable=False),
    sa.Column('revision_number', sa.Integer(), nullable=False),
    sa.Column('document', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('claims', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('guard_decisions', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('changes', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('report', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('parseability_score', sa.Integer(), nullable=False),
    sa.Column('coverage_score', sa.Integer(), nullable=True),
    sa.Column('format_score', sa.Integer(), nullable=False),
    sa.Column('eligibility_status', sa.String(length=20), nullable=False),
    sa.Column('pdf_storage_key', sa.String(length=500), nullable=False),
    sa.Column('pdf_sha256', sa.CHAR(length=64), nullable=False),
    sa.Column('pdf_size_bytes', sa.Integer(), nullable=False),
    sa.Column('docx_storage_key', sa.String(length=500), nullable=False),
    sa.Column('docx_sha256', sa.CHAR(length=64), nullable=False),
    sa.Column('docx_size_bytes', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.CheckConstraint("eligibility_status IN ('COMPATIBLE', 'INCOMPATIBLE', 'UNKNOWN')", name='ck_tailored_resume_revision_eligibility'),
    sa.CheckConstraint("jsonb_typeof(claims) = 'array' AND jsonb_array_length(claims) > 0", name='ck_tailored_resume_revision_claims'),
    sa.CheckConstraint("pdf_sha256 ~ '^[0-9a-f]{64}$' AND docx_sha256 ~ '^[0-9a-f]{64}$'", name='ck_tailored_resume_revision_hashes'),
    sa.CheckConstraint('parseability_score BETWEEN 0 AND 100 AND format_score BETWEEN 0 AND 100 AND (coverage_score IS NULL OR coverage_score BETWEEN 0 AND 100)', name='ck_tailored_resume_revision_scores'),
    sa.CheckConstraint('pdf_size_bytes BETWEEN 1 AND 5242880 AND docx_size_bytes BETWEEN 1 AND 5242880', name='ck_tailored_resume_revision_sizes'),
    sa.CheckConstraint('revision_number BETWEEN 1 AND 3', name='ck_tailored_resume_revision_number'),
    sa.ForeignKeyConstraint(['run_id'], ['tailored_resume_runs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('run_id', 'revision_number', name='uq_tailored_resume_revision_number')
    )
    op.create_index('idx_tailored_resume_revisions_run', 'tailored_resume_revisions', ['run_id'], unique=False)
    op.execute(_IMMUTABLE_FUNCTION)
    for table in ("tailored_resume_runs", "tailored_resume_revisions"):
        op.execute(
            f"CREATE TRIGGER trg_{table}_immutable BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION reject_tailored_resume_update()"
        )


def downgrade() -> None:
    for table in ("tailored_resume_revisions", "tailored_resume_runs"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_immutable ON {table}")
    op.execute("DROP FUNCTION IF EXISTS reject_tailored_resume_update()")
    op.drop_index('idx_tailored_resume_revisions_run', table_name='tailored_resume_revisions')
    op.drop_table('tailored_resume_revisions')
    op.drop_index('idx_tailored_resume_runs_user_job', table_name='tailored_resume_runs')
    op.drop_index('idx_tailored_resume_runs_source_version', table_name='tailored_resume_runs')
    op.drop_table('tailored_resume_runs')
