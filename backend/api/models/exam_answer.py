"""Exam answer model: one saved answer per attempt question."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Text, UniqueConstraint
from sqlalchemy import JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.models.base import (
    Base, created_at_column, updated_at_column, uuid_fk, uuid_pk
)


class ExamAnswer(Base):
    __tablename__ = "exam_answers"
    __table_args__ = (
        UniqueConstraint(
            "attempt_id", "question_id",
            name="uq_exam_answers_attempt_question",
        ),
    )

    id: Mapped[str] = uuid_pk()
    attempt_id: Mapped[str] = uuid_fk(
        "exam_attempts.id", nullable=False, ondelete="CASCADE")
    question_id: Mapped[str] = uuid_fk(
        "exam_questions.id", nullable=False, ondelete="CASCADE")
    selected_option_ids: Mapped[list[str] | None] = mapped_column(
        JSON, nullable=True)
    text_answer: Mapped[str | None] = mapped_column(
        Text, nullable=True)
    saved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False)

    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()

    attempt = relationship("ExamAttempt")
    question = relationship("ExamQuestion")