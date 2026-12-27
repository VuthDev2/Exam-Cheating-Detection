"""Exam attempt model: one student attempt for one exam session."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.models.base import (
    Base, created_at_column, updated_at_column, uuid_fk, uuid_pk
)


class ExamAttempt(Base):
    __tablename__ = "exam_attempts"
    __table_args__ = (
        UniqueConstraint(
            "exam_session_id", "participant_id",
            name="uq_exam_attempts_session_participant",
        ),
        CheckConstraint(
            "status IN ('in_progress', 'submitted', 'expired')",
            name="ck_exam_attempts_status",
        ),
    )

    id: Mapped[str] = uuid_pk()
    exam_session_id: Mapped[str] = uuid_fk(
        "exam_sessions.id", nullable=False)
    participant_id: Mapped[str] = uuid_fk(
        "participants.id", nullable=False)
    status: Mapped[str] = mapped_column(
        String, nullable=False, default="in_progress")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False)
    deadline: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()

    exam_session = relationship("ExamSession")
    participant = relationship("Participant")