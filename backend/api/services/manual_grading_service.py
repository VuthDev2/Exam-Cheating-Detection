"""Manual grading service for long-answer questions."""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from api.errors import APIError
from api.models.exam_answer import ExamAnswer
from api.models.exam_attempt import ExamAttempt
from api.models.exam_grading import (
    ExamGradeAuditLog, ExamQuestionGrade,
)
from api.models.exam_question import ExamQuestion
from api.services.grading_service import GradingService
from api.services.exam_question_correct_answer_service import (
    ExamQuestionCorrectAnswerService,
)


class ManualGradingService:
    def __init__(self):
        self.correct_answer_service = ExamQuestionCorrectAnswerService()

    def grade_question(
        self,
        session: Session,
        attempt_id: str,
        question_id: str,
        awarded_marks: int,
        feedback: str | None,
        grader_id: str,
    ) -> ExamQuestionGrade:
        attempt = session.execute(
            select(ExamAttempt)
            .where(ExamAttempt.id == attempt_id)
            .with_for_update()
        ).scalar_one_or_none()
        if attempt is None:
            raise ValueError("Attempt not found.")
        if attempt.status not in ("submitted", "expired"):
            raise ValueError("Attempt must be submitted or expired.")

        exam = attempt.exam_session.exam
        question = next(
            (item for item in exam.questions if item.id == question_id),
            None,
        )
        if question is None:
            raise ValueError("Question not found.")
        if question.question_type != "long_answer":
            raise ValueError("Only long-answer questions can be manually graded.")

        config = self.correct_answer_service.get_config(
            session, question.id
        )
        if config is None or not config.requires_manual_grading:
            raise ValueError(
                "Question does not require manual grading."
            )

        if awarded_marks < 0 or awarded_marks > question.marks:
            raise ValueError("Awarded marks are out of range.")

        any_grade = session.scalar(
            select(ExamQuestionGrade).where(
                ExamQuestionGrade.attempt_id == attempt.id
            ).limit(1)
        )
        if any_grade is None:
            GradingService().grade_attempt(session, attempt.id)

        existing = session.scalar(
            select(ExamQuestionGrade).where(
                ExamQuestionGrade.attempt_id == attempt.id,
                ExamQuestionGrade.question_id == question.id,
            )
        )
        if existing is not None and existing.grading_method == "automatic":
            raise ValueError(
                "Objective grades cannot be manually changed."
            )

        previous_marks = (
            existing.awarded_marks if existing is not None else None
        )
        previous_feedback = (
            existing.feedback if existing is not None else None
        )

        now = datetime.now(timezone.utc)
        if existing is None:
            grade = ExamQuestionGrade(
                attempt_id=attempt.id,
                question_id=question.id,
                awarded_marks=awarded_marks,
                max_marks=question.marks,
                grading_status="graded",
                grading_method="manual",
                grader_id=grader_id,
                feedback=feedback,
                graded_at=now,
            )
            session.add(grade)
        else:
            existing.awarded_marks = awarded_marks
            existing.max_marks = question.marks
            existing.grading_status = "graded"
            existing.grading_method = "manual"
            existing.grader_id = grader_id
            existing.feedback = feedback
            existing.graded_at = now
            grade = existing

        audit = ExamGradeAuditLog(
            attempt_id=attempt.id,
            question_id=question.id,
            grader_id=grader_id,
            previous_awarded_marks=previous_marks,
            new_awarded_marks=awarded_marks,
            previous_feedback=previous_feedback,
            new_feedback=feedback,
        )
        session.add(audit)

        self._recalculate_attempt_grade(session, attempt, now)
        from api.services.result_service import ResultService

        ResultService().mark_needs_review(session, attempt.id)
        session.flush()
        return grade

    def _recalculate_attempt_grade(
        self, session: Session, attempt: ExamAttempt, now
    ) -> None:
        from api.models.exam_grading import ExamAttemptGrade

        exam = attempt.exam_session.exam
        questions = list(exam.questions)
        grades = {
            grade.question_id: grade
            for grade in session.scalars(
                select(ExamQuestionGrade).where(
                    ExamQuestionGrade.attempt_id == attempt.id
                )
            ).all()
        }

        total_max = 0
        total_awarded = 0
        pending_count = 0
        has_pending = False
        for question in questions:
            total_max += question.marks
            grade = grades.get(question.id)
            if grade is None:
                # Automatic grading may not have run; create pending
                # for long answer, zero for objective? We only
                # recalculate existing grades here.
                if question.question_type == "long_answer":
                    has_pending = True
                    pending_count += 1
                continue
            if grade.grading_status == "pending_manual":
                has_pending = True
                pending_count += 1
                continue
            awarded = grade.awarded_marks
            if awarded is not None:
                total_awarded += awarded

        if not has_pending:
            status = "graded"
        elif pending_count == len(questions):
            status = "pending_manual"
        else:
            status = "partially_graded"

        existing_attempt_grade = session.scalar(
            select(ExamAttemptGrade).where(
                ExamAttemptGrade.attempt_id == attempt.id
            )
        )
        if existing_attempt_grade is None:
            attempt_grade = ExamAttemptGrade(
                attempt_id=attempt.id,
                status=status,
                total_awarded_marks=total_awarded,
                total_max_marks=total_max,
                graded_at=now,
            )
            session.add(attempt_grade)
        else:
            existing_attempt_grade.status = status
            existing_attempt_grade.total_awarded_marks = total_awarded
            existing_attempt_grade.total_max_marks = total_max
            existing_attempt_grade.graded_at = now