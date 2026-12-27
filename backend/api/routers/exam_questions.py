"""Exam question and option management routes."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from api.authorization import require_exam_read
from api.dependencies import get_db, require_role
from api.errors import APIError
from api.models.exam import Exam
from api.models.exam_question import ExamQuestion
from api.models.exam_question_option import ExamQuestionOption
from api.models.user import User
from api.schemas.exam_question import (
    ExamQuestionCorrectAnswerCreate,
    ExamQuestionCorrectAnswerRead,
    ExamQuestionCorrectAnswerUpdate,
    ExamQuestionCreate,
    ExamQuestionImportRequest,
    ExamQuestionImportResult,
    ExamQuestionOptionCreate,
    ExamQuestionOptionRead,
    ExamQuestionOptionReorderRequest,
    ExamQuestionOptionUpdate,
    ExamQuestionRead,
    ExamQuestionReorderRequest,
    ExamQuestionUpdate,
)
from api.services.exam_question_correct_answer_service import (
    ExamQuestionCorrectAnswerService,
)
from api.services.exam_question_import_service import (
    ExamQuestionImportError,
    ExamQuestionImportService,
)
from api.services.exam_question_service import (
    ExamNotDraftError,
    ExamQuestionNotFoundError,
    ExamQuestionOptionNotFoundError,
    ExamQuestionService,
)

router = APIRouter(tags=["exam-questions"])
service = ExamQuestionService()
correct_answer_service = ExamQuestionCorrectAnswerService()
import_service = ExamQuestionImportService()


def _get_exam_or_404(db: Session, exam_id: str) -> Exam:
    exam = service.get_exam(db, exam_id)
    if exam is None:
        raise APIError(404, "not_found", "Exam not found.")
    return exam


def _get_question_or_404(
    db: Session, exam_id: str, question_id: str
) -> ExamQuestion:
    question = service.get_question(db, question_id)
    if question is None or question.exam_id != exam_id:
        raise APIError(404, "not_found", "Question not found.")
    return question


def _get_option_or_404(
    db: Session,
    exam_id: str,
    question_id: str,
    option_id: str,
) -> ExamQuestionOption:
    option = service.get_option(db, option_id)
    if (
        option is None
        or option.question_id != question_id
    ):
        raise APIError(404, "not_found", "Option not found.")
    question = service.get_question(db, question_id)
    if question is None or question.exam_id != exam_id:
        raise APIError(404, "not_found", "Question not found.")
    return option


@router.get(
    "/exams/{exam_id}/questions",
    response_model=list[ExamQuestionRead],
)
def list_exam_questions(
    exam_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator", "supervisor")),
):
    exam = _get_exam_or_404(db, exam_id)
    require_exam_read(db, current_user, exam)
    questions = service.list_questions(db, exam_id)
    return [ExamQuestionRead.model_validate(item) for item in questions]


@router.post(
    "/exams/{exam_id}/questions",
    response_model=ExamQuestionRead,
    status_code=status.HTTP_201_CREATED,
)
def create_exam_question(
    exam_id: str,
    payload: ExamQuestionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    exam = _get_exam_or_404(db, exam_id)
    try:
        question = service.create_question(
            db,
            exam=exam,
            question_type=payload.question_type,
            prompt=payload.prompt,
            marks=payload.marks,
            position=payload.position,
            is_required=payload.is_required,
        )
    except ExamNotDraftError as exc:
        raise APIError(409, "exam_not_draft", str(exc))
    except ValueError as exc:
        raise APIError(409, "conflict", str(exc))
    db.commit()
    db.refresh(question)
    return ExamQuestionRead.model_validate(question)


@router.post(
    "/exams/{exam_id}/questions/import",
    response_model=ExamQuestionImportResult,
    status_code=status.HTTP_201_CREATED,
)
def import_exam_questions(
    exam_id: str,
    payload: ExamQuestionImportRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    exam = _get_exam_or_404(db, exam_id)
    try:
        questions = import_service.import_questions(
            db, exam=exam, content=payload.content
        )
    except ExamNotDraftError as exc:
        raise APIError(409, "exam_not_draft", str(exc))
    except ExamQuestionImportError as exc:
        raise APIError(
            400,
            "invalid_import",
            "Question import failed.",
            details=exc.errors,
        )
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


@router.get(
    "/exams/{exam_id}/questions/{question_id}/correct-answer",
    response_model=ExamQuestionCorrectAnswerRead,
)
def get_exam_question_correct_answer(
    exam_id: str,
    question_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    exam = _get_exam_or_404(db, exam_id)
    question = _get_question_or_404(db, exam_id, question_id)
    config = correct_answer_service.get_config(db, question.id)
    if config is None:
        raise APIError(
            404, "not_found", "Correct-answer configuration not found."
        )
    return ExamQuestionCorrectAnswerRead.model_validate(config)


@router.post(
    "/exams/{exam_id}/questions/{question_id}/correct-answer",
    response_model=ExamQuestionCorrectAnswerRead,
    status_code=status.HTTP_201_CREATED,
)
def create_exam_question_correct_answer(
    exam_id: str,
    question_id: str,
    payload: ExamQuestionCorrectAnswerCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    exam = _get_exam_or_404(db, exam_id)
    question = _get_question_or_404(db, exam_id, question_id)
    try:
        config = correct_answer_service.create_config(
            db,
            exam=exam,
            question=question,
            correct_option_ids=payload.correct_option_ids,
            accepted_text_answers=payload.accepted_text_answers,
            requires_manual_grading=payload.requires_manual_grading,
        )
    except ValueError as exc:
        message = str(exc)
        if "already exists" in message:
            raise APIError(409, "conflict", message)
        if "draft" in message:
            raise APIError(409, "exam_not_draft", message)
        raise APIError(409, "invalid_correct_answer", message)
    db.commit()
    db.refresh(config)
    return ExamQuestionCorrectAnswerRead.model_validate(config)


@router.patch(
    "/exams/{exam_id}/questions/{question_id}/correct-answer",
    response_model=ExamQuestionCorrectAnswerRead,
)
def update_exam_question_correct_answer(
    exam_id: str,
    question_id: str,
    payload: ExamQuestionCorrectAnswerUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    exam = _get_exam_or_404(db, exam_id)
    question = _get_question_or_404(db, exam_id, question_id)
    config = correct_answer_service.get_config(db, question.id)
    if config is None:
        raise APIError(
            404, "not_found", "Correct-answer configuration not found."
        )
    try:
        config = correct_answer_service.update_config(
            db,
            exam=exam,
            question=question,
            config=config,
            correct_option_ids=payload.correct_option_ids,
            accepted_text_answers=payload.accepted_text_answers,
            requires_manual_grading=payload.requires_manual_grading,
            option_ids_provided=(
                "correct_option_ids" in payload.model_fields_set
            ),
            text_answers_provided=(
                "accepted_text_answers" in payload.model_fields_set
            ),
            manual_provided=(
                "requires_manual_grading" in payload.model_fields_set
            ),
        )
    except ValueError as exc:
        message = str(exc)
        if "draft" in message:
            raise APIError(409, "exam_not_draft", message)
        raise APIError(409, "invalid_correct_answer", message)
    db.commit()
    db.refresh(config)
    return ExamQuestionCorrectAnswerRead.model_validate(config)


@router.delete(
    "/exams/{exam_id}/questions/{question_id}/correct-answer",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_exam_question_correct_answer(
    exam_id: str,
    question_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    exam = _get_exam_or_404(db, exam_id)
    question = _get_question_or_404(db, exam_id, question_id)
    config = correct_answer_service.get_config(db, question.id)
    if config is None:
        raise APIError(
            404, "not_found", "Correct-answer configuration not found."
        )
    try:
        correct_answer_service.delete_config(
            db, exam=exam, config=config
        )
    except ValueError as exc:
        message = str(exc)
        if "draft" in message:
            raise APIError(409, "exam_not_draft", message)
        raise APIError(409, "invalid_correct_answer", message)
    db.commit()
    return None


@router.get(
    "/exams/{exam_id}/questions/{question_id}",
    response_model=ExamQuestionRead,
)
def get_exam_question(
    exam_id: str,
    question_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator", "supervisor")),
):
    exam = _get_exam_or_404(db, exam_id)
    require_exam_read(db, current_user, exam)
    question = _get_question_or_404(db, exam_id, question_id)
    return ExamQuestionRead.model_validate(question)


@router.patch(
    "/exams/{exam_id}/questions/{question_id}",
    response_model=ExamQuestionRead,
)
def update_exam_question(
    exam_id: str,
    question_id: str,
    payload: ExamQuestionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    exam = _get_exam_or_404(db, exam_id)
    question = _get_question_or_404(db, exam_id, question_id)
    fields = payload.model_dump(exclude_unset=True)
    try:
        updated = service.update_question(
            db, question=question, **fields
        )
    except ExamNotDraftError as exc:
        raise APIError(409, "exam_not_draft", str(exc))
    except ValueError as exc:
        raise APIError(409, "conflict", str(exc))
    db.commit()
    db.refresh(updated)
    return ExamQuestionRead.model_validate(updated)


@router.delete(
    "/exams/{exam_id}/questions/{question_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_exam_question(
    exam_id: str,
    question_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    exam = _get_exam_or_404(db, exam_id)
    question = _get_question_or_404(db, exam_id, question_id)
    try:
        service.delete_question(db, question=question)
    except ExamNotDraftError as exc:
        raise APIError(409, "exam_not_draft", str(exc))
    except ValueError as exc:
        raise APIError(409, "conflict", str(exc))
    db.commit()
    return None


@router.post(
    "/exams/{exam_id}/questions/reorder",
    response_model=list[ExamQuestionRead],
)
def reorder_exam_questions(
    exam_id: str,
    payload: ExamQuestionReorderRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    exam = _get_exam_or_404(db, exam_id)
    try:
        questions = service.reorder_questions(
            db, exam=exam, question_ids=payload.question_ids
        )
    except ExamNotDraftError as exc:
        raise APIError(409, "exam_not_draft", str(exc))
    except ValueError as exc:
        raise APIError(409, "conflict", str(exc))
    db.commit()
    return [
        ExamQuestionRead.model_validate(item) for item in questions
    ]


@router.get(
    "/exams/{exam_id}/questions/{question_id}/options",
    response_model=list[ExamQuestionOptionRead],
)
def list_exam_question_options(
    exam_id: str,
    question_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator", "supervisor")),
):
    exam = _get_exam_or_404(db, exam_id)
    require_exam_read(db, current_user, exam)
    question = _get_question_or_404(db, exam_id, question_id)
    options = service.list_options(db, question.id)
    return [
        ExamQuestionOptionRead.model_validate(item) for item in options
    ]


@router.post(
    "/exams/{exam_id}/questions/{question_id}/options",
    response_model=ExamQuestionOptionRead,
    status_code=status.HTTP_201_CREATED,
)
def create_exam_question_option(
    exam_id: str,
    question_id: str,
    payload: ExamQuestionOptionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    exam = _get_exam_or_404(db, exam_id)
    question = _get_question_or_404(db, exam_id, question_id)
    try:
        option = service.create_option(
            db,
            question=question,
            option_text=payload.option_text,
            position=payload.position,
        )
    except ExamNotDraftError as exc:
        raise APIError(409, "exam_not_draft", str(exc))
    except ValueError as exc:
        raise APIError(409, "conflict", str(exc))
    db.commit()
    db.refresh(option)
    return ExamQuestionOptionRead.model_validate(option)


@router.patch(
    "/exams/{exam_id}/questions/{question_id}/options/{option_id}",
    response_model=ExamQuestionOptionRead,
)
def update_exam_question_option(
    exam_id: str,
    question_id: str,
    option_id: str,
    payload: ExamQuestionOptionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    exam = _get_exam_or_404(db, exam_id)
    question = _get_question_or_404(db, exam_id, question_id)
    option = _get_option_or_404(
        db, exam_id, question_id, option_id
    )
    fields = payload.model_dump(exclude_unset=True)
    try:
        updated = service.update_option(
            db, option=option, **fields
        )
    except ExamNotDraftError as exc:
        raise APIError(409, "exam_not_draft", str(exc))
    except ValueError as exc:
        raise APIError(409, "conflict", str(exc))
    db.commit()
    db.refresh(updated)
    return ExamQuestionOptionRead.model_validate(updated)


@router.post(
    "/exams/{exam_id}/questions/{question_id}/options/reorder",
    response_model=list[ExamQuestionOptionRead],
)
def reorder_exam_question_options(
    exam_id: str,
    question_id: str,
    payload: ExamQuestionOptionReorderRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    exam = _get_exam_or_404(db, exam_id)
    question = _get_question_or_404(db, exam_id, question_id)
    try:
        options = service.reorder_options(
            db, question=question, option_ids=payload.option_ids
        )
    except ExamNotDraftError as exc:
        raise APIError(409, "exam_not_draft", str(exc))
    except ValueError as exc:
        raise APIError(409, "conflict", str(exc))
    db.commit()
    return [
        ExamQuestionOptionRead.model_validate(item) for item in options
    ]


@router.delete(
    "/exams/{exam_id}/questions/{question_id}/options/{option_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_exam_question_option(
    exam_id: str,
    question_id: str,
    option_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    exam = _get_exam_or_404(db, exam_id)
    question = _get_question_or_404(db, exam_id, question_id)
    option = _get_option_or_404(
        db, exam_id, question_id, option_id
    )
    try:
        service.delete_option(db, option=option)
    except ExamNotDraftError as exc:
        raise APIError(409, "exam_not_draft", str(exc))
    except ValueError as exc:
        raise APIError(409, "conflict", str(exc))
    db.commit()
    return None