"""Reusable question bank routes."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from api.dependencies import get_db, require_role
from api.errors import APIError
from api.models.exam import Exam
from api.models.user import User
from api.schemas.exam_question import (
    ExamQuestionImportResult,
    ExamQuestionRead,
)
from api.schemas.question_bank import (
    ExamQuestionFromBankRequest,
    QuestionBankItemCreate,
    QuestionBankItemRead,
)
from api.services.exam_question_service import (
    ExamNotDraftError,
    ExamQuestionService,
)
from api.services.question_bank_service import (
    QuestionBankNotFoundError,
    QuestionBankService,
)

router = APIRouter(tags=["question-bank"])
service = QuestionBankService()
question_service = ExamQuestionService()


def _to_read(item) -> QuestionBankItemRead:
    return QuestionBankItemRead(
        id=item.id,
        question_type=item.question_type,
        prompt=item.prompt,
        marks=item.marks,
        options=item.options or [],
        accepted_text_answers=item.accepted_text_answers or [],
        requires_manual_grading=item.requires_manual_grading,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


@router.get("/question-bank", response_model=list[QuestionBankItemRead])
def list_question_bank(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    items = service.list_items(db)
    return [_to_read(item) for item in items]


@router.post(
    "/question-bank",
    response_model=QuestionBankItemRead,
    status_code=status.HTTP_201_CREATED,
)
def create_question_bank_item(
    payload: QuestionBankItemCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    try:
        item = service.create_item(
            db,
            created_by=current_user.id,
            question_type=payload.question_type,
            prompt=payload.prompt,
            marks=payload.marks,
            options=[option.model_dump() for option in payload.options],
            accepted_text_answers=payload.accepted_text_answers,
            requires_manual_grading=payload.requires_manual_grading,
        )
    except ValueError as exc:
        raise APIError(409, "invalid_question_bank_item", str(exc))
    db.commit()
    db.refresh(item)
    return _to_read(item)


@router.delete(
    "/question-bank/{item_id}", status_code=status.HTTP_204_NO_CONTENT
)
def delete_question_bank_item(
    item_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    item = service.get_item(db, item_id)
    if item is None:
        raise APIError(404, "not_found", "Question not found in the bank.")
    service.delete_item(db, item)
    db.commit()
    return None


@router.post(
    "/exams/{exam_id}/questions/from-bank",
    response_model=ExamQuestionImportResult,
    status_code=status.HTTP_201_CREATED,
)
def add_exam_questions_from_bank(
    exam_id: str,
    payload: ExamQuestionFromBankRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    exam = question_service.get_exam(db, exam_id)
    if exam is None:
        raise APIError(404, "not_found", "Exam not found.")
    try:
        questions = service.copy_to_exam(
            db, exam=exam, item_ids=payload.item_ids
        )
    except QuestionBankNotFoundError as exc:
        raise APIError(404, "not_found", str(exc))
    except ExamNotDraftError as exc:
        raise APIError(409, "exam_not_draft", str(exc))
    except ValueError as exc:
        raise APIError(409, "conflict", str(exc))
    db.commit()
    for question in questions:
        db.refresh(question)
    return ExamQuestionImportResult(
        imported=len(questions),
        questions=[
            ExamQuestionRead.model_validate(question)
            for question in questions
        ],
    )
