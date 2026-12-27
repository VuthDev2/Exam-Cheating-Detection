"""Correct-answer configuration service."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from api.errors import APIError
from api.models.exam import Exam
from api.models.exam_question import ExamQuestion
from api.models.exam_question_correct_answer import ExamQuestionCorrectAnswer
from api.models.exam_question_option import ExamQuestionOption


class ExamQuestionCorrectAnswerNotFoundError(ValueError):
    pass


class ExamQuestionCorrectAnswerService:
    def get_exam(self, session: Session, exam_id: str):
        from api.models.exam import Exam

        return session.get(Exam, exam_id)

    def get_question(self, session: Session, question_id: str):
        return session.get(ExamQuestion, question_id)

    def get_config(
        self, session: Session, question_id: str
    ) -> ExamQuestionCorrectAnswer | None:
        statement = select(ExamQuestionCorrectAnswer).where(
            ExamQuestionCorrectAnswer.question_id == question_id
        )
        return session.scalar(statement)

    def _require_draft(self, exam) -> None:
        if exam.status != "draft":
            raise ValueError("Correct answers can only be managed for draft exams.")

    def _option_ids(self, question: ExamQuestion) -> set[str]:
        return {option.id for option in question.options}

    def _validate(
        self,
        question: ExamQuestion,
        correct_option_ids: list[str] | None,
        accepted_text_answers: list[str] | None,
        requires_manual_grading: bool,
    ) -> None:
        option_ids = correct_option_ids or []
        text_answers = accepted_text_answers or []
        question_option_ids = self._option_ids(question)

        if any(option_id not in question_option_ids for option_id in option_ids):
            raise ValueError("Option does not belong to this question.")

        qtype = question.question_type
        if qtype == "multiple_choice":
            if len(option_ids) != 1:
                raise ValueError(
                    "Multiple-choice questions require exactly one correct option."
                )
            if text_answers:
                raise ValueError(
                    "Multiple-choice questions cannot have text answers."
                )
            if requires_manual_grading:
                raise ValueError(
                    "Multiple-choice questions are not manually graded."
                )
        elif qtype == "multiple_select":
            if len(option_ids) < 1:
                raise ValueError(
                    "Multiple-select questions require at least one correct option."
                )
            if text_answers:
                raise ValueError(
                    "Multiple-select questions cannot have text answers."
                )
        elif qtype == "true_false":
            if len(option_ids) != 1:
                raise ValueError(
                    "True/false questions require exactly one correct option."
                )
            if text_answers:
                raise ValueError(
                    "True/false questions cannot have text answers."
                )
        elif qtype == "short_answer":
            if option_ids:
                raise ValueError(
                    "Short-answer questions cannot have correct options."
                )
            if not text_answers or any(
                not isinstance(answer, str) or not answer.strip()
                for answer in text_answers
            ):
                raise ValueError(
                    "Short-answer questions require at least one accepted answer."
                )
        elif qtype == "long_answer":
            if option_ids or text_answers:
                raise ValueError(
                    "Long-answer questions do not have automatic correct answers."
                )
            if not requires_manual_grading:
                raise ValueError(
                    "Long-answer questions require manual grading."
                )
        else:
            raise ValueError("Unsupported question type.")

    def create_config(
        self,
        session: Session,
        *,
        exam,
        question: ExamQuestion,
        correct_option_ids: list[str] | None,
        accepted_text_answers: list[str] | None,
        requires_manual_grading: bool,
    ) -> ExamQuestionCorrectAnswer:
        self._require_draft(exam)
        if self.get_config(session, question.id) is not None:
            raise ValueError("Correct-answer configuration already exists.")
        self._validate(
            question,
            correct_option_ids,
            accepted_text_answers,
            requires_manual_grading,
        )
        config = ExamQuestionCorrectAnswer(
            question_id=question.id,
            correct_option_ids=correct_option_ids,
            accepted_text_answers=[
                answer.strip() for answer in (accepted_text_answers or [])
            ] or None,
            requires_manual_grading=requires_manual_grading,
        )
        session.add(config)
        session.flush()
        return config

    def update_config(
        self,
        session: Session,
        *,
        exam,
        question: ExamQuestion,
        config: ExamQuestionCorrectAnswer,
        correct_option_ids: list[str] | None = None,
        accepted_text_answers: list[str] | None = None,
        requires_manual_grading: bool | None = None,
        option_ids_provided: bool = False,
        text_answers_provided: bool = False,
        manual_provided: bool = False,
    ) -> ExamQuestionCorrectAnswer:
        self._require_draft(exam)
        next_option_ids = (
            correct_option_ids if option_ids_provided
            else config.correct_option_ids
        )
        next_text_answers = (
            accepted_text_answers if text_answers_provided
            else config.accepted_text_answers
        )
        next_manual = (
            requires_manual_grading if manual_provided
            else config.requires_manual_grading
        )
        self._validate(
            question, next_option_ids, next_text_answers, next_manual
        )
        config.correct_option_ids = next_option_ids
        config.accepted_text_answers = (
            [answer.strip() for answer in next_text_answers]
            if next_text_answers is not None
            else None
        )
        config.requires_manual_grading = next_manual
        session.flush()
        return config

    def delete_config(
        self, session: Session, *, exam, config
    ) -> None:
        self._require_draft(exam)
        session.delete(config)
        session.flush()