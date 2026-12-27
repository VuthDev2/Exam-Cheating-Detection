"""Add exam questions and options.

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-26
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "exam_questions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "exam_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("question_type", sa.String(), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("marks", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("is_required", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "question_type IN ("
            "'multiple_choice', 'multiple_select', 'true_false', "
            "'short_answer', 'long_answer')",
            name="ck_exam_questions_question_type",
        ),
        sa.CheckConstraint(
            "marks > 0", name="ck_exam_questions_marks_positive"),
        sa.CheckConstraint(
            "position > 0",
            name="ck_exam_questions_position_positive",
        ),
        sa.ForeignKeyConstraint(
            ["exam_id"], ["exams.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "exam_id", "position",
            name="uq_exam_questions_exam_position",
        ),
    )
    op.create_index(
        "ix_exam_questions_exam_id", "exam_questions", ["exam_id"],
        unique=False,
    )

    op.create_table(
        "exam_question_options",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "question_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("option_text", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "length(option_text) > 0",
            name="ck_exam_question_options_option_text_not_empty",
        ),
        sa.CheckConstraint(
            "position > 0",
            name="ck_exam_question_options_position_positive",
        ),
        sa.ForeignKeyConstraint(
            ["question_id"], ["exam_questions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "question_id", "position",
            name="uq_exam_question_options_question_position",
        ),
    )
    op.create_index(
        "ix_exam_question_options_question_id",
        "exam_question_options", ["question_id"], unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_exam_question_options_question_id",
        table_name="exam_question_options",
    )
    op.drop_table("exam_question_options")
    op.drop_index(
        "ix_exam_questions_exam_id", table_name="exam_questions"
    )
    op.drop_table("exam_questions")