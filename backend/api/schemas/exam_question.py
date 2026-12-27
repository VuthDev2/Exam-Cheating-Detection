"""Exam question and option schemas."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

QuestionType = Literal[
    "multiple_choice",
    "multiple_select",
    "true_false",
    "short_answer",
    "long_answer",
]


class ExamQuestionOptionBase(BaseModel):
    option_text: str = Field(min_length=1)
    position: int = Field(ge=1)


class ExamQuestionOptionCreate(ExamQuestionOptionBase):
    model_config = ConfigDict(extra="forbid")


class ExamQuestionOptionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    option_text: str | None = Field(default=None, min_length=1)
    position: int | None = Field(default=None, ge=1)


class ExamQuestionOptionRead(ExamQuestionOptionBase):
    model_config = ConfigDict(from_attributes=True)

    id: str
    question_id: str
    created_at: datetime
    updated_at: datetime


class ExamQuestionBase(BaseModel):
    question_type: QuestionType
    prompt: str = Field(min_length=1)
    marks: int = Field(gt=0)
    position: int = Field(ge=1)
    is_required: bool = True


class ExamQuestionCreate(ExamQuestionBase):
    model_config = ConfigDict(extra="forbid")


class ExamQuestionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_type: QuestionType | None = None
    prompt: str | None = Field(default=None, min_length=1)
    marks: int | None = Field(default=None, gt=0)
    position: int | None = Field(default=None, ge=1)
    is_required: bool | None = None


class ExamQuestionRead(ExamQuestionBase):
    model_config = ConfigDict(from_attributes=True)

    id: str
    exam_id: str
    created_at: datetime
    updated_at: datetime
    options: list[ExamQuestionOptionRead] = []


class ExamQuestionReorderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_ids: list[str] = Field(min_length=1)


class ExamQuestionOptionReorderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    option_ids: list[str] = Field(min_length=1)


class ExamQuestionCorrectAnswerRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    question_id: str
    correct_option_ids: list[str] | None = None
    accepted_text_answers: list[str] | None = None
    requires_manual_grading: bool = False


class ExamQuestionCorrectAnswerCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    correct_option_ids: list[str] | None = None
    accepted_text_answers: list[str] | None = None
    requires_manual_grading: bool = False


class ExamQuestionCorrectAnswerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    correct_option_ids: list[str] | None = None
    accepted_text_answers: list[str] | None = None
    requires_manual_grading: bool | None = None


class ExamQuestionImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=500_000)


class ExamQuestionImportResult(BaseModel):
    imported: int
    questions: list[ExamQuestionRead]