"""Exam answer service."""

from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.models.exam import Exam
from api.models.exam_answer import ExamAnswer
from api.models.exam_attempt import ExamAttempt
from api.models.exam_question import ExamQuestion
from api.models.exam_question_option import ExamQuestionOption
from api.models.participant import Participant
from api.services.exam_attempt_service import (
    AttemptNotFoundError,
    ExamSessionNotFoundError,
    ParticipantNotFoundError,
)


class AttemptNotActiveError(ValueError):
    pass


class AttemptExpiredError(ValueError):
    pass


class QuestionNotInExamError(ValueError):
    pass


class InvalidAnswerError(ValueError):
    pass


class ExamAnswerService:
    def _get_attempt_for_student(
        self,
        session: Session,
        exam_session_id: str,
        student_id: str,
        *,
        allow_terminal: bool = False,
    ) -> ExamAttempt:
        from api.services.exam_attempt_service import ExamAttemptService

        attempt_service = ExamAttemptService()
        exam_session, participant, exam = attempt_service._context(
            session, exam_session_id, student_id
        )
        attempt = session.execute(
            select(ExamAttempt)
            .where(
                ExamAttempt.exam_session_id == exam_session.id,
                ExamAttempt.participant_id == participant.id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if attempt is None:
            raise AttemptNotFoundError("Attempt not found.")
        if allow_terminal:
            return attempt, exam
        if exam_session.status in ("finished", "cancelled"):
            raise AttemptNotActiveError("Attempt is not active.")
        if attempt.status != "in_progress":
            raise AttemptNotActiveError("Attempt is not active.")
        now = datetime.now(timezone.utc)
        deadline = attempt.deadline
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=timezone.utc)
        if now > deadline:
            raise AttemptExpiredError("Attempt deadline has passed.")
        scheduled_end = exam_session.scheduled_end
        if scheduled_end is not None:
            if scheduled_end.tzinfo is None:
                scheduled_end = scheduled_end.replace(tzinfo=timezone.utc)
            if now > scheduled_end:
                raise AttemptExpiredError("Attempt deadline has passed.")
        return attempt, exam

    def list_answers(
        self, session: Session, exam_session_id: str, student_id: str
    ) -> list[ExamAnswer]:
        attempt, exam = self._get_attempt_for_student(
            session, exam_session_id, student_id, allow_terminal=True
        )
        statement = select(ExamAnswer).where(
            ExamAnswer.attempt_id == attempt.id
        )
        return list(session.scalars(statement).all())

    def save_answer(
        self,
        session: Session,
        exam_session_id: str,
        student_id: str,
        question_id: str,
        selected_option_ids: list[str] | None,
        text_answer: str | None,
    ) -> ExamAnswer:
        attempt, exam = self._get_attempt_for_student(
            session, exam_session_id, student_id
        )
        question = session.get(ExamQuestion, question_id)
        if question is None or question.exam_id != exam.id:
            raise QuestionNotInExamError(
                "Question does not belong to this exam."
            )
        self._validate_answer(question, selected_option_ids, text_answer)

        existing = session.scalar(
            select(ExamAnswer).where(
                ExamAnswer.attempt_id == attempt.id,
                ExamAnswer.question_id == question_id,
            )
        )
        now = datetime.now(timezone.utc)
        if existing is None:
            answer = ExamAnswer(
                attempt_id=attempt.id,
                question_id=question_id,
                selected_option_ids=selected_option_ids,
                text_answer=text_answer,
                saved_at=now,
            )
            session.add(answer)
            session.flush()
            return answer
        existing.selected_option_ids = selected_option_ids
        existing.text_answer = text_answer
        existing.saved_at = now
        session.flush()
        return existing

    def _validate_answer(
        self,
        question: ExamQuestion,
        selected_option_ids: list[str] | None,
        text_answer: str | None,
    ) -> None:
        selected = selected_option_ids or []
        qtype = question.question_type
        option_ids = {option.id for option in question.options}

        if any(option_id not in option_ids for option_id in selected):
            raise InvalidAnswerError(
                "Selected option does not belong to this question."
            )

        if qtype == "multiple_choice":
            if len(selected) != 1:
                raise InvalidAnswerError(
                    "Select exactly one option."
                )
            if text_answer is not None and text_answer.strip():
                raise InvalidAnswerError(
                    "Text answer is not allowed."
                )
        elif qtype == "multiple_select":
            if len(selected) < 1:
                raise InvalidAnswerError(
                    "Select at least one option."
                )
            if text_answer is not None and text_answer.strip():
                raise InvalidAnswerError(
                    "Text answer is not allowed."
                )
        elif qtype == "true_false":
            if len(selected) != 1:
                raise InvalidAnswerError(
                    "Select exactly one option."
                )
            if text_answer is not None and text_answer.strip():
                raise InvalidAnswerError(
                    "Text answer is not allowed."
                )
        elif qtype == "short_answer":
            if selected:
                raise InvalidAnswerError(
                    "Options are not allowed."
                )
            if not text_answer or not text_answer.strip():
                raise InvalidAnswerError(
                    "Text answer is required."
                )
        elif qtype == "long_answer":
            if selected:
                raise InvalidAnswerError(
                    "Options are not allowed."
                )
            if not text_answer or not text_answer.strip():
                raise InvalidAnswerError(
                    "Text answer is required."
                )
        else:
            raise InvalidAnswerError("Unsupported question type.")