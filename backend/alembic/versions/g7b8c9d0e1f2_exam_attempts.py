"""Add exam attempts.

Revision ID: g7b8c9d0e1f2
Revises: f6a7b8c9d0e1
Create Date: 2026-12-26
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "g7b8c9d0e1f2"
down_revision = "f6a7b8c9d0e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "exam_attempts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "exam_session_id", postgresql.UUID(as_uuid=True),
            nullable=False),
        sa.Column(
            "participant_id", postgresql.UUID(as_uuid=True),
            nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "deadline", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('in_progress', 'submitted', 'expired')",
            name="ck_exam_attempts_status",
        ),
        sa.ForeignKeyConstraint(
            ["exam_session_id"], ["exam_sessions.id"],
            ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["participant_id"], ["participants.id"],
            ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "exam_session_id", "participant_id",
            name="uq_exam_attempts_session_participant",
        ),
    )
    op.create_index(
        "ix_exam_attempts_exam_session_id",
        "exam_attempts", ["exam_session_id"], unique=False,
    )
    op.create_index(
        "ix_exam_attempts_participant_id",
        "exam_attempts", ["participant_id"], unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_exam_attempts_participant_id",
        table_name="exam_attempts",
    )
    op.drop_index(
        "ix_exam_attempts_exam_session_id",
        table_name="exam_attempts",
    )
    op.drop_table("exam_attempts")