"""Reusable question bank service."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.models.exam import Exam
from api.models.exam_question import ExamQuestion
from api.models.exam_question_option import ExamQuestionOption
from api.models.question_bank_item import QuestionBankItem
from api.services.exam_question_correct_answer_service import (
    ExamQuestionCorrectAnswerService,
)


OPTION_QUESTION_TYPES = ("multiple_choice", "multiple_select", "true_false")


class QuestionBankNotFoundError(ValueError):
    pass


class QuestionBankService:
    """Stores reusable question templates and copies them into exams."""

    def list_items(self, session: Session) -> list[QuestionBankItem]:
        statement = select(QuestionBankItem).order_by(
            QuestionBankItem.created_at.desc(), QuestionBankItem.id.asc()
        )
        return list(session.scalars(statement).all())

    def get_item(
        self, session: Session, item_id: str
    ) -> QuestionBankItem | None:
        return session.get(QuestionBankItem, item_id)

    def _validate(
        self,
        *,
        question_type: str,
        options: list[dict],
        accepted_text_answers: list[str],
        requires_manual_grading: bool,
    ) -> tuple[list[dict], list[str], bool]:
        cleaned_options: list[dict] = []
        for option in options:
            text = str(option.get("text", "")).strip()
            if not text:
                raise ValueError("Option text is required.")
            cleaned_options.append(
                {"text": text, "is_correct": bool(option.get("is_correct"))}
            )
        cleaned_answers = [
            str(answer).strip()
            for answer in accepted_text_answers
            if str(answer).strip()
        ]

        if question_type in OPTION_QUESTION_TYPES:
            if len(cleaned_options) < 2:
                raise ValueError(
                    f"{question_type} questions require at least 2 options."
                )
            if question_type == "true_false" and len(cleaned_options) != 2:
                raise ValueError(
                    "True/false questions require exactly two options."
                )
            correct_count = sum(
                1 for option in cleaned_options if option["is_correct"]
            )
            if question_type in ("multiple_choice", "true_false"):
                if correct_count != 1:
                    raise ValueError(
                        "This question type requires exactly one correct option."
                    )
            elif correct_count < 1:
                raise ValueError(
                    "Multiple-select questions require at least one correct "
                    "option."
                )
            if cleaned_answers:
                raise ValueError(
                    "Choice questions cannot have text answers."
                )
            return cleaned_options, [], False

        if question_type == "short_answer":
            if cleaned_options:
                raise ValueError(
                    "Short-answer questions cannot have options."
                )
            if not cleaned_answers:
                raise ValueError(
                    "Short-answer questions require at least one accepted "
                    "answer."
                )
            return [], cleaned_answers, False

        if question_type == "long_answer":
            if cleaned_options or cleaned_answers:
                raise ValueError(
                    "Long-answer questions do not have automatic answers."
                )
            return [], [], True

        raise ValueError("Unsupported question type.")

    def create_item(
        self,
        session: Session,
        *,
        created_by: str,
        question_type: str,
        prompt: str,
        marks: int,
        options: list[dict],
        accepted_text_answers: list[str],
        requires_manual_grading: bool,
    ) -> QuestionBankItem:
        cleaned_options, cleaned_answers, manual = self._validate(
            question_type=question_type,
            options=options,
            accepted_text_answers=accepted_text_answers,
            requires_manual_grading=requires_manual_grading,
        )
        item = QuestionBankItem(
            question_type=question_type,
            prompt=prompt.strip(),
            marks=marks,
            options=cleaned_options or None,
            accepted_text_answers=cleaned_answers or None,
            requires_manual_grading=manual,
            created_by=created_by,
        )
        session.add(item)
        session.flush()
        return item

    def delete_item(self, session: Session, item: QuestionBankItem) -> None:
        session.delete(item)
        session.flush()

    def copy_to_exam(
        self, session: Session, *, exam: Exam, item_ids: list[str]
    ) -> list[ExamQuestion]:
        if exam.status != "draft":
            raise ValueError(
                "Questions can only be managed for draft exams."
            )
        unique_ids = list(dict.fromkeys(item_ids))
        items: list[QuestionBankItem] = []
        for item_id in unique_ids:
            item = self.get_item(session, item_id)
            if item is None:
                raise QuestionBankNotFoundError(
                    "Question bank item not found."
                )
            items.append(item)

        current_max = session.scalar(
            select(func.max(ExamQuestion.position)).where(
                ExamQuestion.exam_id == exam.id
            )
        ) or 0
        correct_answer_service = ExamQuestionCorrectAnswerService()
        created: list[ExamQuestion] = []
        for offset, item in enumerate(items, start=1):
            question = ExamQuestion(
                exam_id=exam.id,
                question_type=item.question_type,
                prompt=item.prompt,
                marks=item.marks,
                position=int(current_max) + offset,
                is_required=True,
            )
            session.add(question)
            session.flush()

            correct_option_ids: list[str] | None = None
            if item.question_type in OPTION_QUESTION_TYPES:
                correct_option_ids = []
                for pos, option in enumerate(item.options or [], start=1):
                    row = ExamQuestionOption(
                        question_id=question.id,
                        option_text=option["text"],
                        position=pos,
                    )
                    session.add(row)
                    session.flush()
                    if option.get("is_correct"):
                        correct_option_ids.append(row.id)

            correct_answer_service.create_config(
                session,
                exam=exam,
                question=question,
                correct_option_ids=correct_option_ids,
                accepted_text_answers=(
                    list(item.accepted_text_answers or [])
                    if item.question_type == "short_answer"
                    else None
                ),
                requires_manual_grading=(
                    item.question_type == "long_answer"
                ),
            )
            created.append(question)
        return created
