"""Bulk import of exam questions from CSV or JSON content."""

from __future__ import annotations

import csv
import io
import json

from sqlalchemy.orm import Session

from api.models.exam import Exam
from api.models.exam_question import ExamQuestion
from api.services.exam_question_correct_answer_service import (
    ExamQuestionCorrectAnswerService,
)
from api.services.exam_question_service import (
    ExamNotDraftError,
    ExamQuestionService,
)

MAX_IMPORT_CONTENT_CHARS = 500_000
MAX_IMPORT_QUESTIONS = 500

QUESTION_TYPES = (
    "multiple_choice",
    "multiple_select",
    "true_false",
    "short_answer",
    "long_answer",
)

CSV_COLUMNS = (
    "question_type",
    "prompt",
    "marks",
    "is_required",
    "options",
    "correct_answers",
)
REQUIRED_CSV_COLUMNS = ("question_type", "prompt", "marks")
JSON_FIELDS = set(CSV_COLUMNS)


class ExamQuestionImportError(ValueError):
    """Raised when import content cannot be parsed or validated."""

    def __init__(self, errors: list[dict]):
        super().__init__("Question import failed.")
        self.errors = errors


def _as_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value).strip()


def _split_values(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [part.strip() for part in value.split("|") if part.strip()]
    if isinstance(value, list):
        values = [_as_text(item) for item in value]
        if any(not item for item in values):
            raise ValueError("Values must not be blank.")
        return values
    raise ValueError("Expected a list or '|' separated text.")


def _parse_required(value) -> bool:
    if value is None or value == "":
        return True
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ("true", "yes", "y", "1", "required"):
        return True
    if text in ("false", "no", "n", "0", "optional"):
        return False
    raise ValueError("is_required must be true or false.")


def _option_indexes(values: list[str], option_count: int) -> list[int]:
    indexes: list[int] = []
    for value in values:
        try:
            index = int(value)
        except (TypeError, ValueError):
            raise ValueError(
                "correct_answers must use option numbers "
                f"(1-{option_count})."
            ) from None
        if index < 1 or index > option_count:
            raise ValueError(
                f"Correct option {index} is out of range "
                f"(1-{option_count})."
            )
        if index in indexes:
            raise ValueError(
                "correct_answers must not repeat an option number."
            )
        indexes.append(index)
    return indexes


def _normalise_question(raw: dict, row_no: int) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("Each question must be an object.")
    unknown = sorted(set(raw.keys()) - JSON_FIELDS)
    if unknown:
        raise ValueError(
            "Unknown fields: " + ", ".join(unknown) + "."
        )

    question_type = _as_text(raw.get("question_type")).lower()
    if question_type not in QUESTION_TYPES:
        raise ValueError(
            "question_type must be one of: " + ", ".join(QUESTION_TYPES) + "."
        )

    prompt = _as_text(raw.get("prompt"))
    if not prompt:
        raise ValueError("prompt is required.")

    raw_marks = raw.get("marks")
    if isinstance(raw_marks, bool) or raw_marks is None:
        raise ValueError("marks must be a positive whole number.")
    try:
        marks = int(str(raw_marks).strip())
    except (TypeError, ValueError):
        raise ValueError("marks must be a positive whole number.") from None
    if marks <= 0:
        raise ValueError("marks must be a positive whole number.")

    is_required = _parse_required(raw.get("is_required"))

    options = _split_values(raw.get("options"))
    correct_values = _split_values(raw.get("correct_answers"))

    if question_type in ("multiple_choice", "multiple_select"):
        if len(options) < 2:
            raise ValueError(
                f"{question_type} questions need at least two options."
            )
        if question_type == "multiple_choice":
            if len(correct_values) != 1:
                raise ValueError(
                    "multiple_choice questions need exactly one "
                    "correct answer."
                )
        elif not correct_values:
            raise ValueError(
                "multiple_select questions need at least one correct answer."
            )
        correct_indexes = _option_indexes(correct_values, len(options))
        accepted_text_answers = None
        requires_manual_grading = False
    elif question_type == "true_false":
        if not options:
            options = ["True", "False"]
        elif len(options) != 2:
            raise ValueError(
                "true_false questions need exactly two options."
            )
        if len(correct_values) != 1:
            raise ValueError(
                "true_false questions need exactly one correct answer."
            )
        correct_indexes = _option_indexes(correct_values, 2)
        accepted_text_answers = None
        requires_manual_grading = False
    elif question_type == "short_answer":
        if options:
            raise ValueError(
                "short_answer questions must not have options."
            )
        if not correct_values:
            raise ValueError(
                "short_answer questions need at least one accepted answer."
            )
        correct_indexes = []
        accepted_text_answers = correct_values
        requires_manual_grading = False
    else:  # long_answer
        if options or correct_values:
            raise ValueError(
                "long_answer questions must not have options or "
                "correct answers."
            )
        correct_indexes = []
        accepted_text_answers = None
        requires_manual_grading = True

    return {
        "question_type": question_type,
        "prompt": prompt,
        "marks": marks,
        "is_required": is_required,
        "options": options,
        "correct_option_indexes": correct_indexes,
        "accepted_text_answers": accepted_text_answers,
        "requires_manual_grading": requires_manual_grading,
    }


def _parse_csv(text: str) -> list[tuple[int, dict]]:
    rows = list(csv.reader(io.StringIO(text)))
    if not rows or not any(cell.strip() for cell in rows[0]):
        raise ExamQuestionImportError(
            [{"row": 1, "message": "CSV header row is missing."}]
        )
    headers = [cell.strip().lower() for cell in rows[0]]
    unknown = [name for name in headers if name not in CSV_COLUMNS]
    missing = [name for name in REQUIRED_CSV_COLUMNS if name not in headers]
    if unknown:
        raise ExamQuestionImportError(
            [
                {
                    "row": 1,
                    "message": "Unknown CSV columns: "
                    + ", ".join(unknown)
                    + ".",
                }
            ]
        )
    if missing:
        raise ExamQuestionImportError(
            [
                {
                    "row": 1,
                    "message": "Missing CSV columns: "
                    + ", ".join(missing)
                    + ".",
                }
            ]
        )
    if len(set(headers)) != len(headers):
        raise ExamQuestionImportError(
            [{"row": 1, "message": "CSV columns must not repeat."}]
        )

    items: list[tuple[int, dict]] = []
    for row_no, cells in enumerate(rows[1:], start=2):
        if not any(cell.strip() for cell in cells):
            continue
        if len(cells) > len(headers):
            raise ExamQuestionImportError(
                [
                    {
                        "row": row_no,
                        "message": "Row has more cells than the CSV header.",
                    }
                ]
            )
        values = list(cells) + [""] * (len(headers) - len(cells))
        items.append((row_no, dict(zip(headers, values))))
    return items


def _parse_json(text: str) -> list[tuple[int, dict]]:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        raise ExamQuestionImportError(
            [{"row": 1, "message": "File is not valid JSON or CSV."}]
        ) from None
    if isinstance(payload, dict) and "questions" in payload:
        payload = payload["questions"]
    if not isinstance(payload, list):
        raise ExamQuestionImportError(
            [
                {
                    "row": 1,
                    "message": "JSON must be a list of questions or an "
                    "object with a 'questions' list.",
                }
            ]
        )
    return [(index + 1, item) for index, item in enumerate(payload)]


def parse_question_rows(content: str) -> list[dict]:
    """Parse and validate import content into normalised question rows."""
    if not isinstance(content, str):
        raise ExamQuestionImportError(
            [{"row": 0, "message": "Import content must be text."}]
        )
    text = content.lstrip("\ufeff").strip()
    if not text:
        raise ExamQuestionImportError(
            [{"row": 0, "message": "Import content is empty."}]
        )
    if len(text) > MAX_IMPORT_CONTENT_CHARS:
        raise ExamQuestionImportError(
            [
                {
                    "row": 0,
                    "message": "Import content is too large. Use "
                    f"{MAX_IMPORT_CONTENT_CHARS} characters or less.",
                }
            ]
        )

    if text.startswith("[") or text.startswith("{"):
        items = _parse_json(text)
    else:
        items = _parse_csv(text)

    if not items:
        raise ExamQuestionImportError(
            [{"row": 0, "message": "No questions were found in the file."}]
        )
    if len(items) > MAX_IMPORT_QUESTIONS:
        raise ExamQuestionImportError(
            [
                {
                    "row": 0,
                    "message": "A file can contain at most "
                    f"{MAX_IMPORT_QUESTIONS} questions.",
                }
            ]
        )

    normalised: list[dict] = []
    errors: list[dict] = []
    for row_no, raw in items:
        try:
            normalised.append(_normalise_question(raw, row_no))
        except ValueError as exc:
            errors.append({"row": row_no, "message": str(exc)})
    if errors:
        raise ExamQuestionImportError(errors)
    return normalised


class ExamQuestionImportService:
    """Create imported questions, options, and correct answers in one batch."""

    def __init__(self):
        self.question_service = ExamQuestionService()
        self.correct_answer_service = ExamQuestionCorrectAnswerService()

    def import_questions(
        self,
        session: Session,
        *,
        exam: Exam,
        content: str,
    ) -> list[ExamQuestion]:
        if exam.status != "draft":
            raise ExamNotDraftError(
                "Questions can only be imported into draft exams."
            )
        rows = parse_question_rows(content)

        existing = self.question_service.list_questions(session, exam.id)
        next_position = max(
            (question.position for question in existing), default=0
        ) + 1

        created: list[ExamQuestion] = []
        for offset, row in enumerate(rows):
            question = self.question_service.create_question(
                session,
                exam=exam,
                question_type=row["question_type"],
                prompt=row["prompt"],
                marks=row["marks"],
                position=next_position + offset,
                is_required=row["is_required"],
            )
            for option_position, option_text in enumerate(
                row["options"], start=1
            ):
                self.question_service.create_option(
                    session,
                    question=question,
                    option_text=option_text,
                    position=option_position,
                )
            session.flush()
            session.expire(question, ["options"])

            correct_option_ids = None
            if row["correct_option_indexes"]:
                options = self.question_service.list_options(
                    session, question.id
                )
                by_position = {
                    option.position: option.id for option in options
                }
                correct_option_ids = [
                    by_position[index]
                    for index in row["correct_option_indexes"]
                ]

            self.correct_answer_service.create_config(
                session,
                exam=exam,
                question=question,
                correct_option_ids=correct_option_ids,
                accepted_text_answers=row["accepted_text_answers"],
                requires_manual_grading=row["requires_manual_grading"],
            )
            created.append(question)
        session.flush()
        return created
