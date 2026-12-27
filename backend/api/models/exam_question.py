"""ExamQuestion model: one question in one exam."""

from datetime import datetime

from sqlalchemy import CheckConstraint, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.models.base import (
    Base, created_at_column, updated_at_column, uuid_fk, uuid_pk
)


class ExamQuestion(Base):
    __tablename__ = "exam_questions"
    __table_args__ = (
        CheckConstraint(
            "question_type IN ("
            "'multiple_choice', 'multiple_select', 'true_false', "
            "'short_answer', 'long_answer')",
            name="ck_exam_questions_question_type",
        ),
        CheckConstraint(
            "marks > 0", name="ck_exam_questions_marks_positive",
        ),
        CheckConstraint(
            "position > 0", name="ck_exam_questions_position_positive",
        ),
        UniqueConstraint(
            "exam_id", "position",
            name="uq_exam_questions_exam_position",
        ),
        Index("ix_exam_questions_exam_id", "exam_id"),
    )

    id: Mapped[str] = uuid_pk()
    exam_id: Mapped[str] = uuid_fk(
        "exams.id", nullable=False, ondelete="CASCADE")
    question_type: Mapped[str] = mapped_column(String, nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    marks: Mapped[int] = mapped_column(Integer, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    is_required: Mapped[bool] = mapped_column(
        nullable=False, default=True)

    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()

    exam = relationship("Exam", back_populates="questions")
    options = relationship(
        "ExamQuestionOption",
        back_populates="question",
        cascade="all, delete-orphan",
        order_by="ExamQuestionOption.position",
    )