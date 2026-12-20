"""monitoring notice acknowledgements

Revision ID: f421monitoringnoticeack
Revises: c3d4e5f6a7b8
Create Date: 2026-12-20
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f421monitoringnoticeack"
down_revision = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "monitoring_notice_acknowledgements",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("exam_session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("notice_version", sa.String(), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["student_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["exam_session_id"], ["exam_sessions.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "student_id",
            "exam_session_id",
            "notice_version",
            name="uq_monitoring_notice_ack_student_session_version",
        ),
    )
    op.create_index(
        "ix_monitoring_notice_ack_student_exam",
        "monitoring_notice_acknowledgements",
        ["student_id", "exam_session_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_monitoring_notice_ack_student_exam",
        table_name="monitoring_notice_acknowledgements",
    )
    op.drop_table("monitoring_notice_acknowledgements")