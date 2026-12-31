"""Automatic grading service."""

from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.errors import APIError
from api.models.exam_answer import ExamAnswer
from api.models.exam_attempt import ExamAttempt
from api.models.exam_grading import ExamAttemptGrade, ExamQuestionGrade
from api.models.exam_question import ExamQuestion
from api.services.exam_question_correct_answer_service import (
    ExamQuestionCorrectAnswerService,
)


class AttemptNotFinalizedError(ValueError):
    pass


class MissingGradingConfigError(ValueError):
    pass


def try_auto_grade_attempt(session: Session, attempt_id: str | None) -> bool:
    """Grade objective questions without blocking the submit flow.

    Returns True when grading ran. When grading config is missing or the
    attempt is not finalizable, the change is rolled back and the attempt
    stays ungraded so an administrator can run grading later.
    """
    if not attempt_id:
        return False
    try:
        GradingService().grade_attempt(session, attempt_id)
        session.commit()
        return True
    except (MissingGradingConfigError, AttemptNotFinalizedError, ValueError):
        session.rollback()
        return False


class GradingService:
    def __init__(self):
        self.correct_answer_service = ExamQuestionCorrectAnswerService()

    @staticmethod
    def normalize_text(value: str | None) -> str:
        if value is None:
            return ""
        return " ".join(value.strip().casefold().split())

    def grade_attempt(
        self, session: Session, attempt_id: str
    ) -> ExamAttemptGrade:
        attempt = session.execute(
            select(ExamAttempt)
            .where(ExamAttempt.id == attempt_id)
            .with_for_update()
        ).scalar_one_or_none()
        if attempt is None:
            raise ValueError("Attempt not found.")
        if attempt.status not in ("submitted", "expired"):
            raise AttemptNotFinalizedError(
                "Attempt must be submitted or expired."
            )

        exam = attempt.exam_session.exam
        questions = list(exam.questions)
        answers = {
            answer.question_id: answer
            for answer in session.scalars(
                select(ExamAnswer).where(
                    ExamAnswer.attempt_id == attempt.id
                )
            ).all()
        }

        now = datetime.now(timezone.utc)
        question_grades = []
        total_max = 0
        total_awarded = 0
        has_pending = False
        pending_count = 0

        for question in questions:
            max_marks = question.marks
            total_max += max_marks
            answer = answers.get(question.id)
            qtype = question.question_type
            existing = session.scalar(
                select(ExamQuestionGrade).where(
                    ExamQuestionGrade.attempt_id == attempt.id,
                    ExamQuestionGrade.question_id == question.id,
                )
            )
            preserve_manual = False

            if qtype in (
                "multiple_choice",
                "multiple_select",
                "true_false",
            ):
                config = self.correct_answer_service.get_config(
                    session, question.id
                )
                if config is None or not config.correct_option_ids:
                    raise MissingGradingConfigError(
                        "Correct-answer configuration is missing."
                    )
                correct = set(config.correct_option_ids)
                selected = set(
                    answer.selected_option_ids or []
                ) if answer is not None else set()
                awarded = max_marks if selected == correct else 0
                status = "graded"
                method = "automatic"
            elif qtype == "short_answer":
                config = self.correct_answer_service.get_config(
                    session, question.id
                )
                if (
                    config is None
                    or not config.accepted_text_answers
                ):
                    raise MissingGradingConfigError(
                        "Accepted answers are missing."
                    )
                accepted = {
                    self.normalize_text(item)
                    for item in config.accepted_text_answers
                }
                text = answer.text_answer if answer is not None else None
                awarded = (
                    max_marks
                    if self.normalize_text(text) in accepted
                    else 0
                )
                status = "graded"
                method = "automatic"
            elif qtype == "long_answer":
                preserve_manual = (
                    existing is not None
                    and existing.grading_method == "manual"
                    and existing.grading_status == "graded"
                    and existing.awarded_marks is not None
                )
                if preserve_manual:
                    awarded = existing.awarded_marks
                    status = "graded"
                    method = "manual"
                else:
                    awarded = None
                    status = "pending_manual"
                    method = "manual"
                    has_pending = True
                    pending_count += 1
            else:
                raise ValueError("Unsupported question type.")

            if awarded is not None:
                total_awarded += awarded

            if existing is None:
                grade = ExamQuestionGrade(
                    attempt_id=attempt.id,
                    question_id=question.id,
                    awarded_marks=awarded,
                    max_marks=max_marks,
                    grading_status=status,
                    grading_method=method,
                    graded_at=now,
                )
                session.add(grade)
            elif preserve_manual:
                # Re-running automatic grading must not erase a manual
                # long-answer grade or its feedback.
                existing.max_marks = max_marks
            else:
                existing.awarded_marks = awarded
                existing.max_marks = max_marks
                existing.grading_status = status
                existing.grading_method = method
                existing.graded_at = now
            question_grades.append((question.id, status))

        if not has_pending:
            attempt_status = "graded"
        elif pending_count == len(questions):
            attempt_status = "pending_manual"
        else:
            attempt_status = "partially_graded"
        existing_attempt_grade = session.scalar(
            select(ExamAttemptGrade).where(
                ExamAttemptGrade.attempt_id == attempt.id
            )
        )
        if existing_attempt_grade is None:
            attempt_grade = ExamAttemptGrade(
                attempt_id=attempt.id,
                status=attempt_status,
                total_awarded_marks=total_awarded,
                total_max_marks=total_max,
                graded_at=now,
            )
            session.add(attempt_grade)
        else:
            existing_attempt_grade.status = attempt_status
            existing_attempt_grade.total_awarded_marks = total_awarded
            existing_attempt_grade.total_max_marks = total_max
            existing_attempt_grade.graded_at = now
            attempt_grade = existing_attempt_grade

        session.flush()
        from api.services.result_service import ResultService

        ResultService().mark_needs_review(session, attempt.id)
        return attempt_grade