"""QuestionBankItem model: one reusable question in the question bank.

Bank items are standalone question templates. Copying an item into an exam
creates normal exam questions, options, and correct-answer rows, so students,
attempts, and grading always read from the exam's own question set.
"""

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, JSON, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from api.models.base import (
    Base, created_at_column, updated_at_column, uuid_fk, uuid_pk
)


class QuestionBankItem(Base):
    __tablename__ = "question_bank_items"
    __table_args__ = (
        CheckConstraint(
            "question_type IN ("
            "'multiple_choice', 'multiple_select', 'true_false', "
            "'short_answer', 'long_answer')",
            name="ck_question_bank_items_question_type",
        ),
        CheckConstraint(
            "marks > 0", name="ck_question_bank_items_marks_positive"),
    )

    id: Mapped[str] = uuid_pk()
    question_type: Mapped[str] = mapped_column(String, nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    marks: Mapped[int] = mapped_column(Integer, nullable=False)
    options: Mapped[list | None] = mapped_column(JSON, nullable=True)
    accepted_text_answers: Mapped[list | None] = mapped_column(
        JSON, nullable=True)
    requires_manual_grading: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False)
    created_by: Mapped[str | None] = uuid_fk(
        "users.id", nullable=True, ondelete="SET NULL")

    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()
