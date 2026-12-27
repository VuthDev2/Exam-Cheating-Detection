"""exam session supervisors

Revision ID: d4e5f6a7b8c9
Revises: b2c3d4e5f6a7
Create Date: 2026-12-23
"""

import uuid
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
from sqlalchemy.sql import exists, select

revision = "d4e5f6a7b8c9"
down_revision = "b2c3d4e5f6a7"
branch_labels = None
depends_on = None

_UUID = sa.Uuid(as_uuid=False)


def _assignment_table():
    return sa.table(
        "exam_session_supervisors",
        sa.column("id", _UUID),
        sa.column("exam_session_id", _UUID),
        sa.column("supervisor_id", _UUID),
        sa.column("assigned_by", _UUID),
        sa.column("assigned_at", sa.DateTime(timezone=True)),
        sa.column("unassigned_by", _UUID),
        sa.column("unassigned_at", sa.DateTime(timezone=True)),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )


def backfill_legacy_supervisor_assignments(connection) -> int:
    """Create active assignments for supervisor-created exams.

    Returns the number of rows inserted. The NOT EXISTS guard keeps
    the operation idempotent if it is run again.
    """
    sessions = sa.table(
        "exam_sessions",
        sa.column("id", _UUID),
        sa.column("exam_id", _UUID),
    )
    exams = sa.table(
        "exams",
        sa.column("id", _UUID),
        sa.column("created_by", _UUID),
    )
    users = sa.table(
        "users",
        sa.column("id", _UUID),
        sa.column("role", sa.String()),
    )
    assignments = _assignment_table()

    active_exists = exists(
        select(sa.literal(1)).where(
            assignments.c.exam_session_id == sessions.c.id,
            assignments.c.supervisor_id == exams.c.created_by,
            assignments.c.unassigned_at.is_(None),
        )
    )
    query = (
        select(sessions.c.id, exams.c.created_by)
        .select_from(
            sessions.join(exams, exams.c.id == sessions.c.exam_id).join(
                users, users.c.id == exams.c.created_by
            )
        )
        .where(users.c.role == "supervisor", ~active_exists)
        .order_by(sessions.c.id.asc())
    )
    rows = list(connection.execute(query).all())
    now = datetime.now(timezone.utc)
    count = 0
    for session_id, supervisor_id in rows:
        connection.execute(
            assignments.insert().values(
                id=str(uuid.uuid4()),
                exam_session_id=session_id,
                supervisor_id=supervisor_id,
                assigned_by=None,
                assigned_at=now,
                unassigned_by=None,
                unassigned_at=None,
                created_at=now,
                updated_at=now,
            )
        )
        count += 1
    return count


def upgrade() -> None:
    op.create_table(
        "exam_session_supervisors",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "exam_session_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "supervisor_id", postgresql.UUID(as_uuid=True), nullable=False
        ),
        sa.Column("assigned_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "assigned_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.Column(
            "unassigned_by", postgresql.UUID(as_uuid=True), nullable=True
        ),
        sa.Column(
            "unassigned_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "unassigned_at IS NULL OR unassigned_at >= assigned_at",
            name="ck_exam_session_supervisors_unassign_after_assign",
        ),
        sa.ForeignKeyConstraint(
            ["exam_session_id"],
            ["exam_sessions.id"],
            name="fk_exam_session_supervisors_session",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["supervisor_id"],
            ["users.id"],
            name="fk_exam_session_supervisors_supervisor",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["assigned_by"],
            ["users.id"],
            name="fk_exam_session_supervisors_assigned_by",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["unassigned_by"],
            ["users.id"],
            name="fk_exam_session_supervisors_unassigned_by",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_exam_session_supervisors_session",
        "exam_session_supervisors",
        ["exam_session_id"],
        unique=False,
    )
    op.create_index(
        "uq_exam_session_supervisors_active",
        "exam_session_supervisors",
        ["exam_session_id", "supervisor_id"],
        unique=True,
        postgresql_where=sa.text("unassigned_at IS NULL"),
    )
    op.create_index(
        "ix_exam_session_supervisors_supervisor_active",
        "exam_session_supervisors",
        ["supervisor_id", "exam_session_id"],
        unique=False,
        postgresql_where=sa.text("unassigned_at IS NULL"),
    )

    connection = op.get_bind()
    count = backfill_legacy_supervisor_assignments(connection)
    print(f"backfilled_supervisor_assignments={count}")


def downgrade() -> None:
    op.drop_index(
        "ix_exam_session_supervisors_supervisor_active",
        table_name="exam_session_supervisors",
    )
    op.drop_index(
        "uq_exam_session_supervisors_active",
        table_name="exam_session_supervisors",
    )
    op.drop_index(
        "ix_exam_session_supervisors_session",
        table_name="exam_session_supervisors",
    )
    op.drop_table("exam_session_supervisors")
