"""Add exam question correct-answer configuration.

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-12-26
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "f6a7b8c9d0e1"
down_revision = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "exam_question_correct_answers",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "question_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("correct_option_ids", postgresql.JSONB(), nullable=True),
        sa.Column("accepted_text_answers", postgresql.JSONB(), nullable=True),
        sa.Column(
            "requires_manual_grading", sa.Boolean(), nullable=False,
            server_default=sa.text("false")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["question_id"], ["exam_questions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "question_id",
            name="uq_exam_question_correct_answers_question",
        ),
    )
    op.create_index(
        "ix_exam_question_correct_answers_question_id",
        "exam_question_correct_answers",
        ["question_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_exam_question_correct_answers_question_id",
        table_name="exam_question_correct_answers",
    )
    op.drop_table("exam_question_correct_answers")