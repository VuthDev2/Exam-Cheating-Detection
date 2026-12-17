"""initial schema

Revision ID: 8e6957814351
Revises:
Create Date: 2026-12-15

Hand-reviewed after autogeneration: UUID columns use the native
PostgreSQL type (autogeneration against SQLite rendered them as
strings). Everything else matches the models exactly.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = '8e6957814351'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'users',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('email', sa.String(), nullable=False),
        sa.Column('full_name', sa.String(), nullable=False),
        sa.Column('password_hash', sa.String(), nullable=False),
        sa.Column('role', sa.String(), nullable=False),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "role IN ('student', 'supervisor', 'administrator')",
            name='ck_users_role'),
        sa.CheckConstraint(
            "status IN ('active', 'disabled')",
            name='ck_users_status'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('email'),
    )
    op.create_table(
        'exams',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('title', sa.String(), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('scheduled_start', sa.DateTime(timezone=True), nullable=True),
        sa.Column('scheduled_end', sa.DateTime(timezone=True), nullable=True),
        sa.Column('duration_minutes', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column(
            'created_by', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('draft', 'published', 'archived')",
            name='ck_exams_status'),
        sa.CheckConstraint(
            'duration_minutes > 0', name='ck_exams_duration_positive'),
        sa.CheckConstraint(
            'scheduled_end IS NULL OR scheduled_start IS NULL '
            'OR scheduled_end > scheduled_start',
            name='ck_exams_schedule_range'),
        sa.ForeignKeyConstraint(['created_by'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_table(
        'exam_sessions',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            'exam_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('scheduled_start', sa.DateTime(timezone=True),
                  nullable=False),
        sa.Column('scheduled_end', sa.DateTime(timezone=True),
                  nullable=False),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('scheduled', 'running', 'finished', "
            "'cancelled')",
            name='ck_exam_sessions_status'),
        sa.CheckConstraint(
            'ended_at IS NULL OR started_at IS NULL '
            'OR ended_at >= started_at',
            name='ck_exam_sessions_run_range'),
        sa.CheckConstraint(
            'scheduled_end > scheduled_start',
            name='ck_exam_sessions_schedule_range'),
        sa.ForeignKeyConstraint(['exam_id'], ['exams.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_exam_sessions_exam_start', 'exam_sessions',
        ['exam_id', 'scheduled_start'], unique=False)
    op.create_table(
        'participants',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('exam_session_id', postgresql.UUID(as_uuid=True),
                  nullable=False),
        sa.Column('student_id', postgresql.UUID(as_uuid=True),
                  nullable=False),
        sa.Column('join_status', sa.String(), nullable=False),
        sa.Column('joined_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('submitted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "join_status IN ('invited', 'joined', 'submitted', "
            "'absent')",
            name='ck_participants_join_status'),
        sa.CheckConstraint(
            'submitted_at IS NULL OR joined_at IS NULL '
            'OR submitted_at >= joined_at',
            name='ck_participants_submit_after_join'),
        sa.ForeignKeyConstraint(
            ['exam_session_id'], ['exam_sessions.id']),
        sa.ForeignKeyConstraint(['student_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint(
            'exam_session_id', 'student_id',
            name='uq_participants_session_student'),
    )
    op.create_table(
        'monitoring_sessions',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('participant_id', postgresql.UUID(as_uuid=True),
                  nullable=False),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('calibration_status', sa.String(), nullable=False),
        sa.Column('connection_id', sa.String(), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "calibration_status IN ('not_started', 'collecting', "
            "'calibrated', 'failed')",
            name='ck_monitoring_sessions_calibration_status'),
        sa.CheckConstraint(
            "status IN ('pending', 'connecting', 'calibrating', "
            "'monitoring', 'disconnected', 'failed', 'ended')",
            name='ck_monitoring_sessions_status'),
        sa.CheckConstraint(
            'ended_at IS NULL OR started_at IS NULL '
            'OR ended_at >= started_at',
            name='ck_monitoring_sessions_run_range'),
        sa.ForeignKeyConstraint(
            ['participant_id'], ['participants.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('participant_id'),
    )
    op.create_table(
        'monitoring_events',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('monitoring_session_id',
                  postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('event_type', sa.String(), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('confidence', sa.Float(), nullable=True),
        sa.Column('face_count', sa.Integer(), nullable=True),
        sa.Column('occurred_at', sa.DateTime(timezone=True),
                  nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            'confidence IS NULL OR '
            '(confidence >= 0 AND confidence <= 1)',
            name='ck_monitoring_events_confidence_range'),
        sa.CheckConstraint(
            'face_count IS NULL OR face_count >= 0',
            name='ck_monitoring_events_face_count_nonnegative'),
        sa.ForeignKeyConstraint(
            ['monitoring_session_id'], ['monitoring_sessions.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint(
            'id', 'monitoring_session_id',
            name='uq_monitoring_events_id_session'),
    )
    op.create_index(
        'ix_monitoring_events_session_occurred', 'monitoring_events',
        ['monitoring_session_id', 'occurred_at'], unique=False)
    op.create_table(
        'supervisor_reviews',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('monitoring_session_id',
                  postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('monitoring_event_id',
                  postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('reviewer_id', postgresql.UUID(as_uuid=True),
                  nullable=False),
        sa.Column('decision', sa.String(), nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "decision IN ('no_issue', 'needs_attention', "
            "'inconclusive')",
            name='ck_supervisor_reviews_decision_provisional'),
        sa.ForeignKeyConstraint(
            ['monitoring_event_id', 'monitoring_session_id'],
            ['monitoring_events.id',
             'monitoring_events.monitoring_session_id'],
            name='fk_supervisor_reviews_event_session'),
        sa.ForeignKeyConstraint(
            ['monitoring_session_id'], ['monitoring_sessions.id']),
        sa.ForeignKeyConstraint(['reviewer_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )



def downgrade() -> None:
    op.drop_table('supervisor_reviews')
    op.drop_index(
        'ix_monitoring_events_session_occurred',
        table_name='monitoring_events')
    op.drop_table('monitoring_events')
    op.drop_table('monitoring_sessions')
    op.drop_table('participants')
    op.drop_index(
        'ix_exam_sessions_exam_start', table_name='exam_sessions')
    op.drop_table('exam_sessions')
    op.drop_table('exams')
    op.drop_table('users')
