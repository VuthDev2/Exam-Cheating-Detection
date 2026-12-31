"""Reusable question bank schemas."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from api.schemas.exam_question import QuestionType


class QuestionBankOptionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1)
    is_correct: bool = False


class QuestionBankOptionRead(BaseModel):
    text: str
    is_correct: bool = False


class QuestionBankItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_type: QuestionType
    prompt: str = Field(min_length=1)
    marks: int = Field(gt=0)
    options: list[QuestionBankOptionInput] = []
    accepted_text_answers: list[str] = []
    requires_manual_grading: bool = False


class QuestionBankItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    question_type: str
    prompt: str
    marks: int
    options: list[QuestionBankOptionRead] = []
    accepted_text_answers: list[str] = []
    requires_manual_grading: bool = False
    created_at: datetime
    updated_at: datetime


class ExamQuestionFromBankRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_ids: list[str] = Field(min_length=1)
