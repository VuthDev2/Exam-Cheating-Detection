"""Correct-answer configuration for one exam question.

This table is intentionally separate from questions and options so
student-visible schemas never serialize answer keys.
"""

from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Text, UniqueConstraint
from sqlalchemy import JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.models.base import (
    Base, created_at_column, updated_at_column, uuid_fk, uuid_pk
)


class ExamQuestionCorrectAnswer(Base):
    __tablename__ = "exam_question_correct_answers"
    __table_args__ = (
        UniqueConstraint(
            "question_id",
            name="uq_exam_question_correct_answers_question",
        ),
    )

    id: Mapped[str] = uuid_pk()
    question_id: Mapped[str] = uuid_fk(
        "exam_questions.id", nullable=False, ondelete="CASCADE",
        unique=True)
    correct_option_ids: Mapped[list[str] | None] = mapped_column(
        JSON, nullable=True)
    accepted_text_answers: Mapped[list[str] | None] = mapped_column(
        JSON, nullable=True)
    requires_manual_grading: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False)

    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()

    question = relationship("ExamQuestion")