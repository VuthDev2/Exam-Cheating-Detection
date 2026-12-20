from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class RetentionPolicyCreate(BaseModel):
    record_category: str = Field(min_length=1, max_length=100)
    retention_duration_days: int | None = Field(
        default=None, ge=1
    )
    policy_version: str = Field(min_length=1, max_length=50)
    legal_hold_supported: bool = False


class RetentionPolicyUpdate(BaseModel):
    record_category: str | None = Field(
        default=None, min_length=1, max_length=100
    )
    retention_duration_days: int | None = None
    policy_version: str | None = Field(
        default=None, min_length=1, max_length=50
    )
    legal_hold_supported: bool | None = None


class RetentionPolicyApprove(BaseModel):
    approving_authority: str | None = Field(
        default=None, min_length=1, max_length=200
    )
    effective_date: datetime | None = None


class RetentionPolicyRead(BaseModel):
    id: str
    record_category: str
    retention_duration_days: int | None
    policy_version: str
    approval_status: Literal["draft", "approved", "revoked"]
    effective_date: datetime | None
    approving_authority: str | None
    legal_hold_supported: bool
    active: bool
    created_by: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class RetentionDryRunReport(BaseModel):
    evaluation_id: str
    evaluated_at: str
    policy_id: str
    policy_version: str
    record_category: str
    retention_duration_days: int | None
    effective_date: str | None
    candidate_count: int
    excluded_count: int
    blocked_count: int
    unsupported: bool
    legal_hold_status: str
    eligibility_rules: str
    candidate_ids: list[str]
    dependent_counts: dict
