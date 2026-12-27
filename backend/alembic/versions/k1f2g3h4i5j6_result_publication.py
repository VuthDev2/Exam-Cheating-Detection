"""Add result finalization and publication records.

Revision ID: k1f2g3h4i5j6
Revises: j0e1f2g3h4i5
Create Date: 2026-12-26
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "k1f2g3h4i5j6"
down_revision = "j0e1f2g3h4i5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "exam_results",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "attempt_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("awarded_marks", sa.Integer(), nullable=False),
        sa.Column("max_marks", sa.Integer(), nullable=False),
        sa.Column("percentage", sa.Numeric(6, 2), nullable=False),
        sa.Column(
            "needs_review", sa.Boolean(), nullable=False, default=False),
        sa.Column("snapshot", postgresql.JSONB(), nullable=True),
        sa.Column(
            "finalized_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "finalized_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "published_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["attempt_id"], ["exam_attempts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["finalized_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["published_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "attempt_id", name="uq_exam_results_attempt"),
    )
    op.create_index(
        "ix_exam_results_attempt_id",
        "exam_results", ["attempt_id"], unique=True,
    )

    op.create_table(
        "exam_result_publications",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "result_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "published_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["result_id"], ["exam_results.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["published_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_exam_result_publications_result_id",
        "exam_result_publications", ["result_id"], unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_exam_result_publications_result_id",
        table_name="exam_result_publications",
    )
    op.drop_table("exam_result_publications")
    op.drop_index(
        "ix_exam_results_attempt_id", table_name="exam_results",
    )
    op.drop_table("exam_results")