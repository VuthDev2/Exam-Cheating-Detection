"""Supervisor assignment schemas."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class SupervisorAssignmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supervisor_id: str = Field(min_length=1)


class SupervisorAssignmentRead(BaseModel):
    id: str
    exam_session_id: str
    supervisor_id: str
    supervisor_name: str
    supervisor_email: str
    supervisor_status: str
    assigned_by: str | None
    assigned_at: datetime
    unassigned_by: str | None
    unassigned_at: datetime | None


class SupervisorAssignmentListResponse(BaseModel):
    items: list[SupervisorAssignmentRead]
