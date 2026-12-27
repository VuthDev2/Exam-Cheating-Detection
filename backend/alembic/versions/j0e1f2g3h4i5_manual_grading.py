"""Add manual grading support.

Revision ID: j0e1f2g3h4i5
Revises: i9d0e1f2g3h4
Create Date: 2026-12-26
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "j0e1f2g3h4i5"
down_revision = "i9d0e1f2g3h4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "exam_question_grades",
        sa.Column(
            "grader_id", postgresql.UUID(as_uuid=True), nullable=True
        ),
    )
    op.add_column(
        "exam_question_grades",
        sa.Column("feedback", sa.Text(), nullable=True),
    )
    op.create_foreign_key(
        "fk_exam_question_grades_grader_id_users",
        "exam_question_grades", "users",
        ["grader_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index(
        "ix_exam_question_grades_grader_id",
        "exam_question_grades", ["grader_id"], unique=False,
    )

    op.create_table(
        "exam_grade_audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "attempt_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "question_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "grader_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "previous_awarded_marks", sa.Integer(), nullable=True),
        sa.Column(
            "new_awarded_marks", sa.Integer(), nullable=True),
        sa.Column("previous_feedback", sa.Text(), nullable=True),
        sa.Column("new_feedback", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["attempt_id"], ["exam_attempts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["question_id"], ["exam_questions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["grader_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_exam_grade_audit_logs_attempt_id",
        "exam_grade_audit_logs", ["attempt_id"], unique=False,
    )
    op.create_index(
        "ix_exam_grade_audit_logs_question_id",
        "exam_grade_audit_logs", ["question_id"], unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_exam_grade_audit_logs_question_id",
        table_name="exam_grade_audit_logs",
    )
    op.drop_index(
        "ix_exam_grade_audit_logs_attempt_id",
        table_name="exam_grade_audit_logs",
    )
    op.drop_table("exam_grade_audit_logs")
    op.drop_index(
        "ix_exam_question_grades_grader_id",
        table_name="exam_question_grades",
    )
    op.drop_constraint(
        "fk_exam_question_grades_grader_id_users",
        "exam_question_grades", type_="foreignkey",
    )
    op.drop_column("exam_question_grades", "feedback")
    op.drop_column("exam_question_grades", "grader_id")