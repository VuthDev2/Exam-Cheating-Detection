"""Participant schemas."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ParticipantCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_id: str = Field(min_length=1)


class ParticipantUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    join_status: str | None = None


class ParticipantRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    exam_session_id: str
    student_id: str
    student_name: str | None = None
    join_status: str
    joined_at: datetime | None
    submitted_at: datetime | None
    created_at: datetime
    updated_at: datetime