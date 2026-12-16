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
    status: str = "scheduled"
    started_at: datetime | None = None
    ended_at: datetime | None = None

    @model_validator(mode="after")
    def validate_schedule(self):
        for field_name in (
            "scheduled_start",
            "scheduled_end",
            "started_at",
            "ended_at",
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
        if (
            self.started_at is not None
            and self.ended_at is not None
            and self.ended_at < self.started_at
        ):
            raise ValueError(
                "ended_at must be after started_at"
            )
        if self.status not in (
            "scheduled",
            "running",
            "finished",
            "cancelled",
        ):
            raise ValueError("status is invalid")
        return self


class ExamSessionCreate(ExamSessionBase):
    model_config = ConfigDict(extra="forbid")


class ExamSessionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scheduled_start: datetime | None = None
    scheduled_end: datetime | None = None
    status: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None

    @model_validator(mode="after")
    def validate_schedule(self):
        for field_name in (
            "scheduled_start",
            "scheduled_end",
            "started_at",
            "ended_at",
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
        if (
            self.started_at is not None
            and self.ended_at is not None
            and self.ended_at < self.started_at
        ):
            raise ValueError(
                "ended_at must be after started_at"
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
    created_at: datetime
    updated_at: datetime


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int