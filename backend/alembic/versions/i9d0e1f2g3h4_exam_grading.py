"""Add automatic grading records.

Revision ID: i9d0e1f2g3h4
Revises: h8c9d0e1f2g3
Create Date: 2026-12-26
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "i9d0e1f2g3h4"
down_revision = "h8c9d0e1f2g3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "exam_attempt_grades",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "attempt_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column(
            "total_awarded_marks", sa.Integer(), nullable=False),
        sa.Column("total_max_marks", sa.Integer(), nullable=False),
        sa.Column(
            "graded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('graded', 'pending_manual', 'partially_graded')",
            name="ck_exam_attempt_grades_status",
        ),
        sa.ForeignKeyConstraint(
            ["attempt_id"], ["exam_attempts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "attempt_id", name="uq_exam_attempt_grades_attempt"),
    )
    op.create_index(
        "ix_exam_attempt_grades_attempt_id",
        "exam_attempt_grades", ["attempt_id"], unique=True,
    )

    op.create_table(
        "exam_question_grades",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "attempt_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "question_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("awarded_marks", sa.Integer(), nullable=True),
        sa.Column("max_marks", sa.Integer(), nullable=False),
        sa.Column("grading_status", sa.String(), nullable=False),
        sa.Column("grading_method", sa.String(), nullable=False),
        sa.Column(
            "graded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "grading_status IN ('graded', 'pending_manual')",
            name="ck_exam_question_grades_status",
        ),
        sa.CheckConstraint(
            "grading_method IN ('automatic', 'manual')",
            name="ck_exam_question_grades_method",
        ),
        sa.ForeignKeyConstraint(
            ["attempt_id"], ["exam_attempts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["question_id"], ["exam_questions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "attempt_id", "question_id",
            name="uq_exam_question_grades_attempt_question",
        ),
    )
    op.create_index(
        "ix_exam_question_grades_attempt_id",
        "exam_question_grades", ["attempt_id"], unique=False,
    )
    op.create_index(
        "ix_exam_question_grades_question_id",
        "exam_question_grades", ["question_id"], unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_exam_question_grades_question_id",
        table_name="exam_question_grades",
    )
    op.drop_index(
        "ix_exam_question_grades_attempt_id",
        table_name="exam_question_grades",
    )
    op.drop_table("exam_question_grades")
    op.drop_index(
        "ix_exam_attempt_grades_attempt_id",
        table_name="exam_attempt_grades",
    )
    op.drop_table("exam_attempt_grades")