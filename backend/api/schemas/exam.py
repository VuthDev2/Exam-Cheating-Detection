"""Exam and exam-session schemas."""

from datetime import datetime, timezone
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

from api.schemas.user import UserRead  # noqa: F401

T = TypeVar("T")


class ExamBase(BaseModel):
    title: str = Field(min_length=1)
    description: str | None = None
    scheduled_start: datetime | None = None
    scheduled_end: datetime | None = None
    duration_minutes: int = Field(gt=0)
    status: str = "draft"

    @model_validator(mode="after")
    def validate_schedule(self):
        for field_name in ("scheduled_start", "scheduled_end"):
            value = getattr(self, field_name)
            if value is not None and value.tzinfo is None:
                raise ValueError(
                    f"{field_name} must be timezone-aware"
                )
            if value is not None:
                setattr(
                    self, field_name, value.astimezone(timezone.utc)
                )
        if (
            self.scheduled_start is not None
            and self.scheduled_end is not None
            and self.scheduled_end <= self.scheduled_start
        ):
            raise ValueError(
                "scheduled_end must be after scheduled_start"
            )
        if self.status not in ("draft", "published", "archived"):
            raise ValueError("status is invalid")
        return self


class ExamCreate(ExamBase):
    model_config = ConfigDict(extra="forbid")


class ExamUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1)
    description: str | None = None
    scheduled_start: datetime | None = None
    scheduled_end: datetime | None = None
    duration_minutes: int | None = Field(default=None, gt=0)
    status: str | None = None

    @model_validator(mode="after")
    def validate_schedule(self):
        for field_name in ("scheduled_start", "scheduled_end"):
            value = getattr(self, field_name)
            if value is not None and value.tzinfo is None:
                raise ValueError(
                    f"{field_name} must be timezone-aware"
                )
            if value is not None:
                setattr(
                    self, field_name, value.astimezone(timezone.utc)
                )
        if (
            self.scheduled_start is not None
            and self.scheduled_end is not None
            and self.scheduled_end <= self.scheduled_start
        ):
            raise ValueError(
                "scheduled_end must be after scheduled_start"
            )
        if self.status is not None and self.status not in (
            "draft",
            "published",
            "archived",
        ):
            raise ValueError("status is invalid")
        return self


class ExamRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    description: str | None
    scheduled_start: datetime | None
    scheduled_end: datetime | None
    duration_minutes: int
    status: str
    created_by: str
    created_at: datetime
    updated_at: datetime


class ExamSessionBase(BaseModel):
    exam_id: str
    scheduled_start: datetime
    scheduled_end: datetime

    @model_validator(mode="after")
    def validate_schedule(self):
        for field_name in (
            "scheduled_start",
            "scheduled_end",
        ):
            value = getattr(self, field_name)
            if value is not None and value.tzinfo is None:
                raise ValueError(
                    f"{field_name} must be timezone-aware"
                )
            if value is not None:
                setattr(
                    self, field_name, value.astimezone(timezone.utc)
                )
        if self.scheduled_end <= self.scheduled_start:
            raise ValueError(
                "scheduled_end must be after scheduled_start"
            )
        return self


class ExamSessionCreate(ExamSessionBase):
    model_config = ConfigDict(extra="forbid")

    allow_link_join: bool = False
    join_code: str | None = None


class ExamSessionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scheduled_start: datetime | None = None
    scheduled_end: datetime | None = None
    status: str | None = None
    allow_link_join: bool | None = None
    join_code: str | None = None

    @model_validator(mode="after")
    def validate_schedule(self):
        for field_name in (
            "scheduled_start",
            "scheduled_end",
        ):
            value = getattr(self, field_name)
            if value is not None and value.tzinfo is None:
                raise ValueError(
                    f"{field_name} must be timezone-aware"
                )
            if value is not None:
                setattr(
                    self, field_name, value.astimezone(timezone.utc)
                )
        if (
            self.scheduled_start is not None
            and self.scheduled_end is not None
            and self.scheduled_end <= self.scheduled_start
        ):
            raise ValueError(
                "scheduled_end must be after scheduled_start"
            )
        if self.status is not None and self.status not in (
            "scheduled",
            "running",
            "finished",
            "cancelled",
        ):
            raise ValueError("status is invalid")
        return self


class ExamSessionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    exam_id: str
    scheduled_start: datetime
    scheduled_end: datetime
    status: str
    started_at: datetime | None
    ended_at: datetime | None
    allow_link_join: bool = False
    join_code: str | None = None
    created_at: datetime
    updated_at: datetime


class StudentJoinRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    join_code: str | None = None


class StudentExamSessionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    status: str
    scheduled_start: datetime
    scheduled_end: datetime
    started_at: datetime | None
    ended_at: datetime | None
    allow_link_join: bool = False
    requires_join_code: bool = False


class StudentExamSummary(BaseModel):
    title: str
    instructions: str | None = None
    duration_minutes: int
    external_exam_url: str | None = None


class StudentParticipationSummary(BaseModel):
    join_status: str
    joined_at: datetime | None
    submitted_at: datetime | None


class StudentMonitoringNoticeSummary(BaseModel):
    notice_version: str
    acknowledged: bool
    acknowledged_at: datetime | None = None


class StudentMonitoringSummary(BaseModel):
    id: str | None = None
    status: str | None = None
    calibration_status: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    readiness: str
    blocking_reasons: list[str] = []


class StudentExamSessionActions(BaseModel):
    can_acknowledge_notice: bool = False
    can_join: bool = False
    can_start_monitoring: bool = False
    can_restart_monitoring: bool = False
    can_submit: bool = False
    can_start_attempt: bool = False


class StudentAttemptSummary(BaseModel):
    id: str
    status: str
    started_at: datetime
    deadline: datetime
    submitted_at: datetime | None = None


class StudentExamSessionContext(BaseModel):
    session: StudentExamSessionSummary
    exam: StudentExamSummary
    participation: StudentParticipationSummary
    monitoring_notice: StudentMonitoringNoticeSummary
    monitoring: StudentMonitoringSummary
    attempt: StudentAttemptSummary | None = None
    actions: StudentExamSessionActions


class ExamAttemptRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    exam_session_id: str
    participant_id: str
    status: str
    started_at: datetime
    deadline: datetime
    submitted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class StudentExamQuestionOptionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    option_text: str
    position: int


class StudentExamQuestionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    question_type: str
    prompt: str
    marks: int
    position: int
    is_required: bool
    options: list[StudentExamQuestionOptionRead] = []


class ExamAnswerSave(BaseModel):
    model_config = ConfigDict(extra="forbid")

    selected_option_ids: list[str] | None = None
    text_answer: str | None = None


class ExamAnswerRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    attempt_id: str
    question_id: str
    selected_option_ids: list[str] | None = None
    text_answer: str | None = None
    saved_at: datetime
    created_at: datetime
    updated_at: datetime


class SubmissionReceiptRead(BaseModel):
    exam_title: str
    status: str
    submitted_at: datetime | None = None
    answered_count: int
    unanswered_count: int
    total_questions: int


class QuestionGradeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    question_id: str
    awarded_marks: int | None = None
    max_marks: int
    grading_status: str
    grading_method: str
    graded_at: datetime


class AttemptGradingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    attempt_id: str
    status: str
    total_awarded_marks: int
    total_max_marks: int
    graded_at: datetime
    question_grades: list[QuestionGradeRead] = []


class ManualGradeSave(BaseModel):
    awarded_marks: int = Field(ge=0)
    feedback: str | None = None


class ManualGradingQuestionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    question_id: str
    prompt: str
    question_type: str
    max_marks: int
    student_answer_text: str | None = None
    selected_option_ids: list[str] = []
    awarded_marks: int | None = None
    feedback: str | None = None
    grading_status: str
    grading_method: str | None = None
    grader_id: str | None = None
    graded_at: datetime | None = None


class ManualGradingSummaryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    attempt_id: str
    status: str
    total_awarded_marks: int
    total_max_marks: int
    graded_at: datetime | None = None
    questions: list[ManualGradingQuestionRead] = []


class PublicationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    result_id: str
    published_by: str | None = None
    published_at: datetime


class ResultRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    attempt_id: str
    status: str
    awarded_marks: int
    max_marks: int
    percentage: float
    needs_review: bool
    finalized_at: datetime
    finalized_by: str | None = None
    published_at: datetime | None = None
    published_by: str | None = None
    snapshot: list[dict] | None = None


class StudentResultRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    attempt_id: str
    exam_title: str
    awarded_marks: int
    max_marks: int
    percentage: float
    published_at: datetime | None = None


class PendingFinalizationRead(BaseModel):
    attempt_id: str
    exam_title: str
    grading_status: str
    needs_review: bool


class ExamScoreSummaryRead(BaseModel):
    exam_id: str
    exam_title: str
    published_count: int
    average_percentage: float
    highest_percentage: float
    lowest_percentage: float


class StudentAnswerReviewItem(BaseModel):
    question_id: str
    prompt: str
    question_type: str
    max_marks: int
    awarded_marks: int | None = None
    feedback: str | None = None
    answer_text: str | None = None
    selected_option_texts: list[str] = []


class StudentResultReviewRead(BaseModel):
    attempt_id: str
    exam_title: str
    awarded_marks: int
    max_marks: int
    percentage: float
    published_at: datetime | None = None
    questions: list[StudentAnswerReviewItem] = []


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int