"""Exam question and option service."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from api.errors import APIError
from api.models.exam import Exam
from api.models.exam_question import ExamQuestion
from api.models.exam_question_option import ExamQuestionOption


class ExamQuestionNotFoundError(ValueError):
    """Raised when a question does not exist."""


class ExamQuestionOptionNotFoundError(ValueError):
    """Raised when an option does not exist."""


class ExamNotDraftError(ValueError):
    """Raised when an exam is not a draft."""


class ExamQuestionService:
    """Database operations for exam questions and options."""

    def get_exam(self, session: Session, exam_id: str) -> Exam | None:
        return session.get(Exam, exam_id)

    def list_questions(
        self, session: Session, exam_id: str
    ) -> list[ExamQuestion]:
        statement = (
            select(ExamQuestion)
            .where(ExamQuestion.exam_id == exam_id)
            .order_by(ExamQuestion.position.asc(), ExamQuestion.id.asc())
        )
        return list(session.scalars(statement).all())

    def get_question(
        self, session: Session, question_id: str
    ) -> ExamQuestion | None:
        return session.get(ExamQuestion, question_id)

    def get_option(
        self, session: Session, option_id: str
    ) -> ExamQuestionOption | None:
        return session.get(ExamQuestionOption, option_id)

    def _require_draft(self, exam: Exam) -> None:
        if exam.status != "draft":
            raise ExamNotDraftError(
                "Questions can only be managed for draft exams."
            )

    def create_question(
        self,
        session: Session,
        *,
        exam: Exam,
        question_type: str,
        prompt: str,
        marks: int,
        position: int,
        is_required: bool = True,
    ) -> ExamQuestion:
        self._require_draft(exam)
        existing = session.scalar(
            select(ExamQuestion).where(
                ExamQuestion.exam_id == exam.id,
                ExamQuestion.position == position,
            )
        )
        if existing is not None:
            raise ValueError("Question position is already used.")
        question = ExamQuestion(
            exam_id=exam.id,
            question_type=question_type,
            prompt=prompt,
            marks=marks,
            position=position,
            is_required=is_required,
        )
        session.add(question)
        session.flush()
        return question

    def _objective_minimum(self, question_type: str) -> int:
        if question_type in (
            "multiple_choice",
            "multiple_select",
            "true_false",
        ):
            return 2
        return 0

    def _validate_type_options(
        self, session: Session, question: ExamQuestion, question_type: str
    ) -> None:
        options = self.list_options(session, question.id)
        count = len(options)
        minimum = self._objective_minimum(question_type)
        if count < minimum:
            raise ValueError(
                f"{question_type} questions require at least "
                f"{minimum} options."
            )
        if question_type == "true_false" and count != 2:
            raise ValueError(
                "True/false questions require exactly two options."
            )

    def update_question(
        self,
        session: Session,
        *,
        question: ExamQuestion,
        **fields,
    ) -> ExamQuestion:
        exam = question.exam
        if exam is None:
            exam = session.get(Exam, question.exam_id)
        if exam is None:
            raise ExamQuestionNotFoundError("Exam not found.")
        self._require_draft(exam)

        if (
            "question_type" in fields
            and fields["question_type"] is not None
            and fields["question_type"] != question.question_type
        ):
            self._validate_type_options(
                session, question, fields["question_type"]
            )

        if "position" in fields and fields["position"] is not None:
            new_position = fields["position"]
            existing = session.scalar(
                select(ExamQuestion).where(
                    ExamQuestion.exam_id == question.exam_id,
                    ExamQuestion.position == new_position,
                    ExamQuestion.id != question.id,
                )
            )
            if existing is not None:
                raise ValueError("Question position is already used.")

        allowed = {
            "question_type",
            "prompt",
            "marks",
            "position",
            "is_required",
        }
        for key, value in fields.items():
            if key not in allowed:
                continue
            if value is None:
                continue
            setattr(question, key, value)
        session.flush()
        return question

    def delete_question(
        self, session: Session, *, question: ExamQuestion
    ) -> None:
        exam = question.exam
        if exam is None:
            exam = session.get(Exam, question.exam_id)
        if exam is None:
            raise ExamQuestionNotFoundError("Exam not found.")
        self._require_draft(exam)
        session.delete(question)
        session.flush()

    def list_options(
        self, session: Session, question_id: str
    ) -> list[ExamQuestionOption]:
        statement = (
            select(ExamQuestionOption)
            .where(ExamQuestionOption.question_id == question_id)
            .order_by(
                ExamQuestionOption.position.asc(),
                ExamQuestionOption.id.asc(),
            )
        )
        return list(session.scalars(statement).all())

    def create_option(
        self,
        session: Session,
        *,
        question: ExamQuestion,
        option_text: str,
        position: int,
    ) -> ExamQuestionOption:
        exam = question.exam
        if exam is None:
            exam = session.get(Exam, question.exam_id)
        if exam is None:
            raise ExamQuestionNotFoundError("Exam not found.")
        self._require_draft(exam)
        existing = session.scalar(
            select(ExamQuestionOption).where(
                ExamQuestionOption.question_id == question.id,
                ExamQuestionOption.position == position,
            )
        )
        if existing is not None:
            raise ValueError("Option position is already used.")
        if question.question_type == "true_false":
            count = len(self.list_options(session, question.id))
            if count >= 2:
                raise ValueError(
                    "True/false questions require exactly two options."
                )
        option = ExamQuestionOption(
            question_id=question.id,
            option_text=option_text,
            position=position,
        )
        session.add(option)
        session.flush()
        return option

    def update_option(
        self,
        session: Session,
        *,
        option: ExamQuestionOption,
        **fields,
    ) -> ExamQuestionOption:
        question = option.question
        if question is None:
            question = session.get(ExamQuestion, option.question_id)
        if question is None:
            raise ExamQuestionOptionNotFoundError("Question not found.")
        exam = question.exam
        if exam is None:
            exam = session.get(Exam, question.exam_id)
        if exam is None:
            raise ExamQuestionOptionNotFoundError("Exam not found.")
        self._require_draft(exam)

        if "position" in fields and fields["position"] is not None:
            new_position = fields["position"]
            existing = session.scalar(
                select(ExamQuestionOption).where(
                    ExamQuestionOption.question_id == option.question_id,
                    ExamQuestionOption.position == new_position,
                    ExamQuestionOption.id != option.id,
                )
            )
            if existing is not None:
                raise ValueError("Option position is already used.")

        allowed = {"option_text", "position"}
        for key, value in fields.items():
            if key not in allowed:
                continue
            if value is None:
                continue
            setattr(option, key, value)
        session.flush()
        return option

    def delete_option(
        self, session: Session, *, option: ExamQuestionOption
    ) -> None:
        question = option.question
        if question is None:
            question = session.get(ExamQuestion, option.question_id)
        if question is None:
            raise ExamQuestionOptionNotFoundError("Question not found.")
        exam = question.exam
        if exam is None:
            exam = session.get(Exam, question.exam_id)
        if exam is None:
            raise ExamQuestionOptionNotFoundError("Exam not found.")
        self._require_draft(exam)
        remaining = len(self.list_options(session, option.question_id)) - 1
        question_type = question.question_type
        minimum = self._objective_minimum(question_type)
        if remaining < minimum:
            raise ValueError(
                f"{question_type} questions require at least "
                f"{minimum} options."
            )
        if question_type == "true_false" and remaining != 2:
            raise ValueError(
                "True/false questions require exactly two options."
            )
        session.delete(option)
        session.flush()

    def reorder_questions(
        self,
        session: Session,
        *,
        exam: Exam,
        question_ids: list[str],
    ) -> list[ExamQuestion]:
        self._require_draft(exam)
        questions = self.list_questions(session, exam.id)
        by_id = {question.id: question for question in questions}
        existing_ids = [question.id for question in questions]
        if len(question_ids) != len(set(question_ids)):
            raise ValueError("Question IDs must not contain duplicates.")
        if set(question_ids) != set(existing_ids):
            raise ValueError(
                "Question IDs must include every question for the exam."
            )
        for index, question in enumerate(questions):
            question.position = 100000 + index + 1
        session.flush()
        for new_position, question_id in enumerate(
            question_ids, start=1
        ):
            by_id[question_id].position = new_position
        session.flush()
        return self.list_questions(session, exam.id)

    def reorder_options(
        self,
        session: Session,
        *,
        question: ExamQuestion,
        option_ids: list[str],
    ) -> list[ExamQuestionOption]:
        exam = question.exam
        if exam is None:
            exam = session.get(Exam, question.exam_id)
        if exam is None:
            raise ExamQuestionNotFoundError("Exam not found.")
        self._require_draft(exam)
        options = self.list_options(session, question.id)
        by_id = {option.id: option for option in options}
        existing_ids = [option.id for option in options]
        if len(option_ids) != len(set(option_ids)):
            raise ValueError("Option IDs must not contain duplicates.")
        if set(option_ids) != set(existing_ids):
            raise ValueError(
                "Option IDs must include every option for the question."
            )
        for index, option in enumerate(options):
            option.position = 100000 + index + 1
        session.flush()
        for new_position, option_id in enumerate(
            option_ids, start=1
        ):
            by_id[option_id].position = new_position
        session.flush()
        return self.list_options(session, question.id)