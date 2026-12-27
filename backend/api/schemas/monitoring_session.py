"""Monitoring session schemas."""

from datetime import datetime

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class MonitoringSessionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    participant_id: str
    status: str
    calibration_status: str
    started_at: datetime | None
    ended_at: datetime | None
    created_at: datetime
    updated_at: datetime
    # Worker availability derived from the application registry.
    # A running worker does not imply camera readiness or
    # calibration completion.
    worker_available: bool = False
    worker_state: str = "unavailable"


class StudentMonitoringSessionRead(BaseModel):
    """Student-safe monitoring session projection."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    status: str
    calibration_status: str
    started_at: datetime | None
    ended_at: datetime | None


class StudentMonitoringSessionStartResponse(BaseModel):
    monitoring_session: StudentMonitoringSessionRead


class StudentMonitoringSessionStopResponse(BaseModel):
    monitoring_session: StudentMonitoringSessionRead
    result: str


class MonitoringEventRead(BaseModel):
    """Read-only view of one monitoring event observation."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    event_type: str
    description: str
    confidence: Optional[float] = None
    face_count: Optional[int] = None
    occurred_at: datetime


class MonitoringAudioSample(BaseModel):
    """One microphone loudness sample from the student browser."""

    model_config = ConfigDict(extra="forbid")

    level: float = Field(ge=0.0, le=1.0)


class SupervisorReviewCreate(BaseModel):
    """Request body for creating one supervisor review."""

    model_config = ConfigDict(extra="forbid")

    decision: Literal[
        "no_issue", "needs_attention", "inconclusive"
    ]
    monitoring_event_id: Optional[str] = None
    notes: Optional[str] = None


class SupervisorReviewRead(BaseModel):
    """Read-only view of one supervisor review."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    monitoring_session_id: str
    monitoring_event_id: Optional[str] = None
    reviewer_id: str
    decision: str
    notes: Optional[str] = None
    created_at: datetime


class MonitoringSessionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str | None = None
    calibration_status: str | None = None


class MonitoringSessionStartResponse(BaseModel):
    """Response for starting one monitoring session worker."""

    monitoring_session: MonitoringSessionRead
    worker_available: bool
    worker_state: str


class MonitoringSessionStopResponse(BaseModel):
    """Response for stopping one monitoring session worker."""

    monitoring_session: MonitoringSessionRead
    worker_available: bool
    worker_state: str
    result: str


class MonitoringNoticeAcknowledgementCreate(BaseModel):
    """Request body for acknowledging the monitoring notice."""

    model_config = ConfigDict(extra="forbid")

    notice_version: str


class MonitoringNoticeAcknowledgementRead(BaseModel):
    """Read-only view of a monitoring notice acknowledgement."""

    model_config = ConfigDict(from_attributes=True)

    notice_version: str
    acknowledged: bool
    acknowledged_at: datetime | None = None