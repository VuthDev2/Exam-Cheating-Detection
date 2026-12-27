"""ExamQuestionOption model: one option for one question."""

from datetime import datetime

from sqlalchemy import CheckConstraint, Index, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.models.base import (
    Base, created_at_column, updated_at_column, uuid_fk, uuid_pk
)


class ExamQuestionOption(Base):
    __tablename__ = "exam_question_options"
    __table_args__ = (
        CheckConstraint(
            "length(option_text) > 0",
            name="ck_exam_question_options_option_text_not_empty",
        ),
        CheckConstraint(
            "position > 0",
            name="ck_exam_question_options_position_positive",
        ),
        UniqueConstraint(
            "question_id", "position",
            name="uq_exam_question_options_question_position",
        ),
        Index("ix_exam_question_options_question_id", "question_id"),
    )

    id: Mapped[str] = uuid_pk()
    question_id: Mapped[str] = uuid_fk(
        "exam_questions.id", nullable=False, ondelete="CASCADE")
    option_text: Mapped[str] = mapped_column(Text, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)

    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()

    question = relationship("ExamQuestion", back_populates="options")