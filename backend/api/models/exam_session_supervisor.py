"""Explicit supervisor assignments to individual exam sessions.

One row is one assignment period. Unassignment closes the row by
setting ``unassigned_at`` and ``unassigned_by``; rows are never
deleted on unassignment so assignment history stays available.

A partial unique index allows only one active row for each
(session, supervisor) pair, while inactive rows remain as history.
"""

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import CheckConstraint, DateTime, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.models.base import (
    Base, created_at_column, updated_at_column, uuid_fk, uuid_pk
)


class ExamSessionSupervisor(Base):
    __tablename__ = "exam_session_supervisors"
    __table_args__ = (
        CheckConstraint(
            "unassigned_at IS NULL OR unassigned_at >= assigned_at",
            name="ck_exam_session_supervisors_unassign_after_assign",
        ),
        Index(
            "ix_exam_session_supervisors_session",
            "exam_session_id",
        ),
        Index(
            "uq_exam_session_supervisors_active",
            "exam_session_id",
            "supervisor_id",
            unique=True,
            postgresql_where=sa.text("unassigned_at IS NULL"),
            sqlite_where=sa.text("unassigned_at IS NULL"),
        ),
        Index(
            "ix_exam_session_supervisors_supervisor_active",
            "supervisor_id",
            "exam_session_id",
            postgresql_where=sa.text("unassigned_at IS NULL"),
            sqlite_where=sa.text("unassigned_at IS NULL"),
        ),
    )

    id: Mapped[str] = uuid_pk()
    exam_session_id: Mapped[str] = uuid_fk(
        "exam_sessions.id", nullable=False, ondelete="CASCADE"
    )
    supervisor_id: Mapped[str] = uuid_fk(
        "users.id", nullable=False, ondelete="RESTRICT"
    )
    assigned_by: Mapped[str | None] = uuid_fk(
        "users.id", nullable=True, ondelete="SET NULL"
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    unassigned_by: Mapped[str | None] = uuid_fk(
        "users.id", nullable=True, ondelete="SET NULL"
    )
    unassigned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()

    exam_session = relationship(
        "ExamSession", back_populates="supervisor_assignments"
    )
    supervisor = relationship(
        "User",
        foreign_keys=[supervisor_id],
        back_populates="session_assignments",
    )
    assigner = relationship("User", foreign_keys=[assigned_by])
    unassigner = relationship("User", foreign_keys=[unassigned_by])
