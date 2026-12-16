"""Participant model: one student inside one exam session."""

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.models.base import (
    Base, created_at_column, updated_at_column, uuid_fk, uuid_pk
)


class Participant(Base):
    __tablename__ = "participants"
    __table_args__ = (
        UniqueConstraint(
            "exam_session_id", "student_id",
            name="uq_participants_session_student",
        ),
        CheckConstraint(
            "join_status IN ('invited', 'joined', 'submitted', 'absent')",
            name="ck_participants_join_status",
        ),
        CheckConstraint(
            "submitted_at IS NULL OR joined_at IS NULL "
            "OR submitted_at >= joined_at",
            name="ck_participants_submit_after_join",
        ),
    )

    id: Mapped[str] = uuid_pk()
    exam_session_id: Mapped[str] = uuid_fk(
        "exam_sessions.id", nullable=False)
    student_id: Mapped[str] = uuid_fk(
        "users.id", nullable=False)
    join_status: Mapped[str] = mapped_column(
        String, nullable=False, default="invited")
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()

    exam_session = relationship(
        "ExamSession", back_populates="participants")
    student = relationship("User", back_populates="participations")
    monitoring_session = relationship(
        "MonitoringSession", back_populates="participant", uselist=False)
