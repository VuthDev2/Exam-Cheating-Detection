"""Grading records for one exam attempt."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.models.base import (
    Base, created_at_column, updated_at_column, uuid_fk, uuid_pk
)


class ExamAttemptGrade(Base):
    __tablename__ = "exam_attempt_grades"
    __table_args__ = (
        UniqueConstraint(
            "attempt_id", name="uq_exam_attempt_grades_attempt"
        ),
        CheckConstraint(
            "status IN ('graded', 'pending_manual', 'partially_graded')",
            name="ck_exam_attempt_grades_status",
        ),
    )

    id: Mapped[str] = uuid_pk()
    attempt_id: Mapped[str] = uuid_fk(
        "exam_attempts.id", nullable=False, ondelete="CASCADE",
        unique=True)
    status: Mapped[str] = mapped_column(String, nullable=False)
    total_awarded_marks: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0)
    total_max_marks: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0)
    graded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False)

    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()

    attempt = relationship("ExamAttempt")
    question_grades = relationship(
        "ExamQuestionGrade",
        primaryjoin=(
            "ExamQuestionGrade.attempt_id == ExamAttemptGrade.attempt_id"
        ),
        foreign_keys="ExamQuestionGrade.attempt_id",
        cascade="all, delete-orphan",
        viewonly=False,
    )


class ExamQuestionGrade(Base):
    __tablename__ = "exam_question_grades"
    __table_args__ = (
        UniqueConstraint(
            "attempt_id", "question_id",
            name="uq_exam_question_grades_attempt_question",
        ),
        CheckConstraint(
            "grading_status IN ('graded', 'pending_manual')",
            name="ck_exam_question_grades_status",
        ),
        CheckConstraint(
            "grading_method IN ('automatic', 'manual')",
            name="ck_exam_question_grades_method",
        ),
    )

    id: Mapped[str] = uuid_pk()
    attempt_id: Mapped[str] = uuid_fk(
        "exam_attempts.id", nullable=False, ondelete="CASCADE")
    question_id: Mapped[str] = uuid_fk(
        "exam_questions.id", nullable=False, ondelete="CASCADE")
    awarded_marks: Mapped[int | None] = mapped_column(
        Integer, nullable=True)
    max_marks: Mapped[int] = mapped_column(Integer, nullable=False)
    grading_status: Mapped[str] = mapped_column(String, nullable=False)
    grading_method: Mapped[str] = mapped_column(String, nullable=False)
    grader_id: Mapped[str | None] = uuid_fk(
        "users.id", nullable=True, ondelete="SET NULL")
    feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    graded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False)

    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()

    attempt_grade = relationship(
        "ExamAttemptGrade",
        primaryjoin=(
            "ExamQuestionGrade.attempt_id == ExamAttemptGrade.attempt_id"
        ),
        foreign_keys="ExamQuestionGrade.attempt_id",
        viewonly=True,
    )
    question = relationship("ExamQuestion")


class ExamGradeAuditLog(Base):
    __tablename__ = "exam_grade_audit_logs"

    id: Mapped[str] = uuid_pk()
    attempt_id: Mapped[str] = uuid_fk(
        "exam_attempts.id", nullable=False, ondelete="CASCADE")
    question_id: Mapped[str] = uuid_fk(
        "exam_questions.id", nullable=False, ondelete="CASCADE")
    grader_id: Mapped[str | None] = uuid_fk(
        "users.id", nullable=True, ondelete="SET NULL")
    previous_awarded_marks: Mapped[int | None] = mapped_column(
        Integer, nullable=True)
    new_awarded_marks: Mapped[int | None] = mapped_column(
        Integer, nullable=True)
    previous_feedback: Mapped[str | None] = mapped_column(
        Text, nullable=True)
    new_feedback: Mapped[str | None] = mapped_column(
        Text, nullable=True)
    created_at: Mapped[datetime] = created_at_column()

    attempt = relationship("ExamAttempt")
    question = relationship("ExamQuestion")
    grader = relationship("User")