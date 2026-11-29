"""Add email reader connections, recruiting mail events, proposals and stage history.

Revision ID: c5a9d3e7f1b4
Revises: b8d4e2f6a9c1
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c5a9d3e7f1b4"
down_revision = "b8d4e2f6a9c1"
branch_labels = None
depends_on = None

_APPEND_ONLY = ("recruiting_mail_events", "application_stage_events")
_FUNCTION = """
CREATE OR REPLACE FUNCTION reject_history_update() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'mail events and stage history are append-only'
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$ LANGUAGE plpgsql
"""


def upgrade() -> None:
    op.create_table('mail_connections',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('provider', sa.String(length=30), nullable=False),
    sa.Column('label', sa.String(length=80), nullable=False),
    sa.Column('token_sha256', sa.CHAR(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.Column('last_sync_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("provider IN ('GEMINI_GMAIL', 'SCRIPT_GMAIL')", name='ck_mail_connection_provider'),
    sa.CheckConstraint("token_sha256 ~ '^[0-9a-f]{64}$'", name='ck_mail_connection_token'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('token_sha256', name='uq_mail_connection_token')
    )
    op.create_index('idx_mail_connections_user', 'mail_connections', ['user_id'], unique=False)
    op.create_table('recruiting_mail_events',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('connection_id', sa.UUID(), nullable=True),
    sa.Column('source', sa.String(length=20), nullable=False),
    sa.Column('provider_message_key', sa.String(length=200), nullable=False),
    sa.Column('thread_key', sa.String(length=200), nullable=True),
    sa.Column('sender_domain', sa.String(length=255), nullable=True),
    sa.Column('subject', sa.String(length=500), nullable=True),
    sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('event_type', sa.String(length=40), nullable=False),
    sa.Column('classifier', sa.String(length=30), nullable=False),
    sa.Column('parser_version', sa.String(length=40), nullable=False),
    sa.Column('confidence', sa.Numeric(precision=3, scale=2), nullable=False),
    sa.Column('classification_reason', sa.String(length=300), nullable=False),
    sa.Column('evidence_excerpt', sa.String(length=300), nullable=True),
    sa.Column('reader_suggested_type', sa.String(length=40), nullable=True),
    sa.Column('match_method', sa.String(length=20), nullable=False),
    sa.Column('match_confidence', sa.Numeric(precision=3, scale=2), nullable=False),
    sa.Column('match_reason', sa.String(length=300), nullable=False),
    sa.Column('match_candidates', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.CheckConstraint("source IN ('READER', 'PASTE')", name='ck_mail_event_source'),
    sa.CheckConstraint('confidence BETWEEN 0 AND 1 AND match_confidence BETWEEN 0 AND 1', name='ck_mail_event_confidence'),
    sa.ForeignKeyConstraint(['connection_id'], ['mail_connections.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'provider_message_key', name='uq_mail_event_user_message')
    )
    op.create_index('idx_mail_events_user_thread', 'recruiting_mail_events', ['user_id', 'thread_key'], unique=False)
    op.create_table('application_stage_events',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('application_id', sa.UUID(), nullable=False),
    sa.Column('stage', sa.String(length=20), nullable=False),
    sa.Column('phase', sa.String(length=12), nullable=True),
    sa.Column('rejection_stage', sa.String(length=20), nullable=True),
    sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('source', sa.String(length=12), nullable=False),
    sa.Column('mail_event_id', sa.UUID(), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.CheckConstraint("(stage = 'REJECTION') = (rejection_stage IS NOT NULL)", name='ck_stage_event_rejection_stage'),
    sa.CheckConstraint("phase IS NULL OR phase IN ('INVITED', 'COMPLETED')", name='ck_stage_event_phase'),
    sa.CheckConstraint("source IN ('MANUAL', 'EMAIL', 'BROWSER')", name='ck_stage_event_source'),
    sa.CheckConstraint("stage IN ('APPLIED', 'OA', 'RECRUITER_SCREEN', 'R1', 'R2', 'R3_PLUS', 'OFFER', 'REJECTION', 'WITHDRAWAL')", name='ck_stage_event_stage'),
    sa.ForeignKeyConstraint(['application_id'], ['applications.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['mail_event_id'], ['recruiting_mail_events.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_stage_events_application', 'application_stage_events', ['application_id', 'occurred_at'], unique=False)
    op.create_index('idx_stage_events_user', 'application_stage_events', ['user_id'], unique=False)
    op.create_index('uq_stage_event_mail', 'application_stage_events', ['mail_event_id', 'stage'], unique=True, postgresql_where=sa.text('mail_event_id IS NOT NULL'))
    op.create_table('mail_event_proposals',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('mail_event_id', sa.UUID(), nullable=False),
    sa.Column('application_id', sa.UUID(), nullable=True),
    sa.Column('event_type', sa.String(length=40), nullable=False),
    sa.Column('status', sa.String(length=20), server_default=sa.text("'PENDING'"), nullable=False),
    sa.Column('decided_by', sa.String(length=20), nullable=True),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('outcome_note', sa.String(length=300), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.CheckConstraint("(status = 'PENDING' AND decided_at IS NULL) OR (status <> 'PENDING' AND decided_at IS NOT NULL)", name='ck_mail_proposal_decision'),
    sa.CheckConstraint("status IN ('PENDING', 'ACCEPTED', 'IGNORED', 'AUTO_APPLIED')", name='ck_mail_proposal_status'),
    sa.ForeignKeyConstraint(['application_id'], ['applications.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['mail_event_id'], ['recruiting_mail_events.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('mail_event_id', 'event_type', name='uq_mail_proposal_event_type')
    )
    op.create_index('idx_mail_proposals_user_status', 'mail_event_proposals', ['user_id', 'status'], unique=False)
    op.execute(_FUNCTION)
    for table in _APPEND_ONLY:
        op.execute(
            f"CREATE TRIGGER trg_{table}_append_only BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION reject_history_update()"
        )


def downgrade() -> None:
    for table in _APPEND_ONLY:
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_append_only ON {table}")
    op.execute("DROP FUNCTION IF EXISTS reject_history_update()")
    op.drop_index('idx_mail_proposals_user_status', table_name='mail_event_proposals')
    op.drop_table('mail_event_proposals')
    op.drop_index('uq_stage_event_mail', table_name='application_stage_events', postgresql_where=sa.text('mail_event_id IS NOT NULL'))
    op.drop_index('idx_stage_events_user', table_name='application_stage_events')
    op.drop_index('idx_stage_events_application', table_name='application_stage_events')
    op.drop_table('application_stage_events')
    op.drop_index('idx_mail_events_user_thread', table_name='recruiting_mail_events')
    op.drop_table('recruiting_mail_events')
    op.drop_index('idx_mail_connections_user', table_name='mail_connections')
    op.drop_table('mail_connections')
