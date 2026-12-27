"""Add exam answers.

Revision ID: h8c9d0e1f2g3
Revises: g7b8c9d0e1f2
Create Date: 2026-12-26
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "h8c9d0e1f2g3"
down_revision = "g7b8c9d0e1f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "exam_answers",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "attempt_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "question_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("selected_option_ids", postgresql.JSONB(), nullable=True),
        sa.Column("text_answer", sa.Text(), nullable=True),
        sa.Column(
            "saved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["attempt_id"], ["exam_attempts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["question_id"], ["exam_questions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "attempt_id", "question_id",
            name="uq_exam_answers_attempt_question",
        ),
    )
    op.create_index(
        "ix_exam_answers_attempt_id",
        "exam_answers", ["attempt_id"], unique=False,
    )
    op.create_index(
        "ix_exam_answers_question_id",
        "exam_answers", ["question_id"], unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_exam_answers_question_id", table_name="exam_answers")
    op.drop_index(
        "ix_exam_answers_attempt_id", table_name="exam_answers")
    op.drop_table("exam_answers")