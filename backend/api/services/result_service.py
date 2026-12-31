"""Result finalization and publication service."""

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.models.exam import Exam
from api.models.exam_answer import ExamAnswer
from api.models.exam_attempt import ExamAttempt
from api.models.exam_grading import ExamQuestionGrade
from api.models.exam_result import ExamResult, ExamResultPublication
from api.models.exam_session import ExamSession
from api.models.user import User


class ResultNotReadyError(ValueError):
    pass


class ResultService:
    def mark_needs_review(self, session: Session, attempt_id: str) -> None:
        result = session.scalar(
            select(ExamResult).where(ExamResult.attempt_id == attempt_id)
        )
        if result is not None:
            result.needs_review = True
            session.flush()

    def _percentage(self, awarded: int, maximum: int) -> Decimal:
        if maximum <= 0:
            return Decimal("0.00")
        value = (Decimal(awarded) / Decimal(maximum)) * Decimal(100)
        return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def finalize(
        self, session: Session, attempt_id: str, admin_id: str
    ) -> ExamResult:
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
        questions = list(exam.questions)
        grades = {
            grade.question_id: grade
            for grade in session.scalars(
                select(ExamQuestionGrade).where(
                    ExamQuestionGrade.attempt_id == attempt.id
                )
            ).all()
        }

        for question in questions:
            grade = grades.get(question.id)
            if grade is None or grade.grading_status == "pending_manual":
                raise ResultNotReadyError(
                    "All questions must be graded before finalization."
                )
            if grade.awarded_marks is None:
                raise ResultNotReadyError(
                    "All questions must have final marks."
                )
            if grade.awarded_marks > grade.max_marks:
                raise ResultNotReadyError(
                    "Awarded marks exceed maximum marks."
                )

        total_awarded = sum(
            grades[q.id].awarded_marks or 0 for q in questions
        )
        total_max = sum(q.marks for q in questions)
        if total_awarded > total_max:
            raise ResultNotReadyError("Total marks are inconsistent.")

        snapshot = [
            {
                "question_id": question.id,
                "awarded_marks": grades[question.id].awarded_marks,
                "max_marks": grades[question.id].max_marks,
                "status": grades[question.id].grading_status,
            }
            for question in questions
        ]

        now = datetime.now(timezone.utc)
        percentage = self._percentage(total_awarded, total_max)

        existing = session.scalar(
            select(ExamResult).where(
                ExamResult.attempt_id == attempt.id
            )
        )
        if existing is not None:
            if existing.status == "published" and not existing.needs_review:
                return existing
            # Recalculated results return to "finalized" so an already
            # published result is never changed while students can see it.
            existing.status = "finalized"
            existing.awarded_marks = total_awarded
            existing.max_marks = total_max
            existing.percentage = percentage
            existing.needs_review = False
            existing.snapshot = snapshot
            existing.finalized_at = now
            existing.finalized_by = admin_id
            session.flush()
            return existing

        try:
            with session.begin_nested():
                result = ExamResult(
                    attempt_id=attempt.id,
                    status="finalized",
                    awarded_marks=total_awarded,
                    max_marks=total_max,
                    percentage=percentage,
                    needs_review=False,
                    snapshot=snapshot,
                    finalized_at=now,
                    finalized_by=admin_id,
                )
                session.add(result)
        except IntegrityError:
            # A concurrent finalization created the unique result row.
            result = session.scalar(
                select(ExamResult).where(
                    ExamResult.attempt_id == attempt.id
                )
            )
            if result is None:
                raise
            return result
        session.flush()
        return result

    def publish(
        self, session: Session, attempt_id: str, admin_id: str
    ) -> ExamResult:
        result = session.scalar(
            select(ExamResult)
            .where(ExamResult.attempt_id == attempt_id)
            .with_for_update()
        )
        if result is None:
            raise ValueError("Result not found.")
        if result.status not in ("finalized", "published"):
            raise ValueError("Result must be finalized before publication.")

        now = datetime.now(timezone.utc)
        if result.status == "published":
            return result

        # Conditional update: only one concurrent request can move the
        # result from finalized to published.
        updated = session.execute(
            update(ExamResult)
            .where(
                ExamResult.id == result.id,
                ExamResult.status == "finalized",
            )
            .values(
                status="published",
                published_at=now,
                published_by=admin_id,
            )
            .execution_options(synchronize_session=False)
        )
        if updated.rowcount == 0:
            session.expire(result)
            return session.scalar(
                select(ExamResult).where(ExamResult.id == result.id)
            )
        publication = ExamResultPublication(
            result_id=result.id,
            published_by=admin_id,
            published_at=now,
        )
        session.add(publication)
        session.flush()
        session.refresh(result)
        return result

    def list_pending_finalization(self, session: Session):
        attempts = session.scalars(
            select(ExamAttempt).where(
                ExamAttempt.status.in_(("submitted", "expired"))
            )
        ).all()
        output = []
        for attempt in attempts:
            result = session.scalar(
                select(ExamResult).where(
                    ExamResult.attempt_id == attempt.id
                )
            )
            if result is None or result.needs_review:
                output.append((attempt, result))
        return output

    def score_summary_by_exam(self, session: Session) -> list[dict]:
        rows = session.execute(
            select(ExamResult, Exam)
            .join(
                ExamAttempt,
                ExamAttempt.id == ExamResult.attempt_id,
            )
            .join(
                ExamSession,
                ExamSession.id == ExamAttempt.exam_session_id,
            )
            .join(Exam, Exam.id == ExamSession.exam_id)
            .where(ExamResult.status == "published")
        ).all()
        grouped: dict[str, dict] = {}
        for result, exam in rows:
            entry = grouped.setdefault(
                exam.id,
                {
                    "exam_id": exam.id,
                    "exam_title": exam.title,
                    "scores": [],
                },
            )
            entry["scores"].append(float(result.percentage))
        summary = []
        for entry in grouped.values():
            scores = entry["scores"]
            summary.append(
                {
                    "exam_id": entry["exam_id"],
                    "exam_title": entry["exam_title"],
                    "published_count": len(scores),
                    "average_percentage": round(
                        sum(scores) / len(scores), 2
                    ),
                    "highest_percentage": round(max(scores), 2),
                    "lowest_percentage": round(min(scores), 2),
                }
            )
        summary.sort(key=lambda item: item["exam_title"].casefold())
        return summary

    def get_student_review(
        self, session: Session, user_id: str, attempt_id: str
    ) -> dict | None:
        attempt = session.get(ExamAttempt, attempt_id)
        if attempt is None or attempt.participant.student_id != user_id:
            return None
        result = session.scalar(
            select(ExamResult).where(
                ExamResult.attempt_id == attempt_id,
                ExamResult.status == "published",
            )
        )
        if result is None:
            return None
        exam = attempt.exam_session.exam
        answers = {
            answer.question_id: answer
            for answer in session.scalars(
                select(ExamAnswer).where(
                    ExamAnswer.attempt_id == attempt.id
                )
            ).all()
        }
        grades = {
            grade.question_id: grade
            for grade in session.scalars(
                select(ExamQuestionGrade).where(
                    ExamQuestionGrade.attempt_id == attempt.id
                )
            ).all()
        }
        questions = []
        for question in exam.questions:
            answer = answers.get(question.id)
            grade = grades.get(question.id)
            option_texts: list[str] = []
            if answer is not None and answer.selected_option_ids:
                text_by_id = {
                    option.id: option.option_text
                    for option in question.options
                }
                option_texts = [
                    text_by_id[option_id]
                    for option_id in answer.selected_option_ids
                    if option_id in text_by_id
                ]
            questions.append(
                {
                    "question_id": question.id,
                    "prompt": question.prompt,
                    "question_type": question.question_type,
                    "max_marks": question.marks,
                    "awarded_marks": (
                        grade.awarded_marks if grade is not None else None
                    ),
                    "feedback": (
                        grade.feedback if grade is not None else None
                    ),
                    "answer_text": (
                        answer.text_answer if answer is not None else None
                    ),
                    "selected_option_texts": option_texts,
                }
            )
        return {
            "attempt_id": attempt.id,
            "exam_title": exam.title,
            "awarded_marks": result.awarded_marks,
            "max_marks": result.max_marks,
            "percentage": float(result.percentage),
            "published_at": result.published_at,
            "questions": questions,
        }

    def list_student_results(self, session: Session, user_id: str):
        attempts = session.scalars(
            select(ExamAttempt)
        ).all()
        # Filter by participant owner.
        owned = []
        for attempt in attempts:
            if attempt.participant.student_id != user_id:
                continue
            result = session.scalar(
                select(ExamResult).where(
                    ExamResult.attempt_id == attempt.id,
                    ExamResult.status == "published",
                )
            )
            if result is not None:
                owned.append((attempt, result))
        return owned