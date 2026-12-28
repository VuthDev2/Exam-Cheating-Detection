"""ExamSession model: one scheduled occurrence of an exam."""

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.models.base import (
    Base, created_at_column, updated_at_column, uuid_fk, uuid_pk
)


class ExamSession(Base):
    __tablename__ = "exam_sessions"
    __table_args__ = (
        CheckConstraint(
            "ended_at IS NULL OR started_at IS NULL "
            "OR ended_at >= started_at",
            name="ck_exam_sessions_run_range",
        ),
        CheckConstraint(
            "scheduled_end > scheduled_start",
            name="ck_exam_sessions_schedule_range",
        ),
        CheckConstraint(
            "status IN ('scheduled', 'running', 'finished', 'cancelled')",
            name="ck_exam_sessions_status",
        ),
        Index(
            "ix_exam_sessions_exam_start",
            "exam_id", "scheduled_start",
        ),
    )

    id: Mapped[str] = uuid_pk()
    exam_id: Mapped[str] = uuid_fk("exams.id", nullable=False)
    scheduled_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False)
    scheduled_end: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String, nullable=False, default="scheduled")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=True)
    allow_link_join: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    join_code: Mapped[str | None] = mapped_column(String, nullable=True)

    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()

    exam = relationship("Exam", back_populates="sessions")
    participants = relationship(
        "Participant", back_populates="exam_session"
    )
    supervisor_assignments = relationship(
        "ExamSessionSupervisor", back_populates="exam_session"
    )
