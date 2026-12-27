"""Exam model: the exam definition created by a supervisor."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.models.base import (
    Base, created_at_column, updated_at_column, uuid_fk, uuid_pk
)


class Exam(Base):
    __tablename__ = "exams"
    __table_args__ = (
        CheckConstraint(
            "duration_minutes > 0", name="ck_exams_duration_positive"),
        CheckConstraint(
            "status IN ('draft', 'published', 'archived')",
            name="ck_exams_status",
        ),
        CheckConstraint(
            "scheduled_end IS NULL OR scheduled_start IS NULL "
            "OR scheduled_end > scheduled_start",
            name="ck_exams_schedule_range",
        ),
    )

    id: Mapped[str] = uuid_pk()
    title: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    scheduled_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=True)
    scheduled_end: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=True)
    duration_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String, nullable=False, default="draft")
    created_by: Mapped[str] = uuid_fk(
        "users.id", nullable=False)

    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()

    creator = relationship("User", back_populates="exams_created")
    sessions = relationship("ExamSession", back_populates="exam")
    questions = relationship(
        "ExamQuestion", back_populates="exam",
        cascade="all, delete-orphan",
        order_by="ExamQuestion.position",
    )
