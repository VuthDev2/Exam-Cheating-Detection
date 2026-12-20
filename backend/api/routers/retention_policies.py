"""Retention policy configuration routes (Phase 9.2-F4.4.2)."""

from datetime import datetime

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from api.dependencies import get_db, require_role
from api.errors import APIError
from api.models.user import User
from api.schemas.retention_policy import (
    RetentionPolicyApprove,
    RetentionPolicyCreate,
    RetentionPolicyRead,
    RetentionDryRunReport,
    RetentionPolicyUpdate,
)
from api.services.retention_evaluation_service import (
    evaluate_all,
    evaluate_policy,
    is_policy_eligible,
)
from api.services.retention_policy_service import (
    RetentionPolicyService,
)

router = APIRouter(tags=["retention-policies"])


@router.get(
    "/retention-policies",
    response_model=list[RetentionPolicyRead],
)
def list_retention_policies(
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_role("administrator")),
):
    service = RetentionPolicyService()
    return [
        RetentionPolicyRead.model_validate(item)
        for item in service.list_policies(db)
    ]


@router.post(
    "/retention-policies",
    response_model=RetentionPolicyRead,
    status_code=status.HTTP_201_CREATED,
)
def create_retention_policy(
    payload: RetentionPolicyCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    service = RetentionPolicyService()
    policy = service.create_policy(
        db,
        record_category=payload.record_category,
        retention_duration_days=payload.retention_duration_days,
        policy_version=payload.policy_version,
        legal_hold_supported=payload.legal_hold_supported,
        created_by=current_user.id,
    )
    db.commit()
    db.refresh(policy)
    return RetentionPolicyRead.model_validate(policy)


@router.get(
    "/retention-policies/{policy_id}",
    response_model=RetentionPolicyRead,
)
def get_retention_policy(
    policy_id: str,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_role("administrator")),
):
    service = RetentionPolicyService()
    policy = service.get_policy(db, policy_id)
    if policy is None:
        raise APIError(404, "not_found", "Retention policy not found.")
    return RetentionPolicyRead.model_validate(policy)


@router.patch(
    "/retention-policies/{policy_id}",
    response_model=RetentionPolicyRead,
)
def update_retention_policy(
    policy_id: str,
    payload: RetentionPolicyUpdate,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_role("administrator")),
):
    service = RetentionPolicyService()
    policy = service.get_policy(db, policy_id)
    if policy is None:
        raise APIError(404, "not_found", "Retention policy not found.")
    fields = payload.model_dump(exclude_unset=True)
    service.update_policy(db, policy, **fields)
    db.commit()
    db.refresh(policy)
    return RetentionPolicyRead.model_validate(policy)


@router.post(
    "/retention-policies/{policy_id}/approve",
    response_model=RetentionPolicyRead,
)
def approve_retention_policy(
    policy_id: str,
    payload: RetentionPolicyApprove,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("administrator")),
):
    service = RetentionPolicyService()
    policy = service.get_policy(db, policy_id)
    if policy is None:
        raise APIError(404, "not_found", "Retention policy not found.")
    service.approve_policy(
        db,
        policy,
        approving_authority=(
            current_user.email or current_user.id
        ),
        effective_date=payload.effective_date,
    )
    db.commit()
    db.refresh(policy)
    return RetentionPolicyRead.model_validate(policy)


@router.post(
    "/retention-policies/{policy_id}/activate",
    response_model=RetentionPolicyRead,
)
def activate_retention_policy(
    policy_id: str,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_role("administrator")),
):
    service = RetentionPolicyService()
    policy = service.get_policy(db, policy_id)
    if policy is None:
        raise APIError(404, "not_found", "Retention policy not found.")
    service.activate_policy(db, policy)
    db.commit()
    db.refresh(policy)
    return RetentionPolicyRead.model_validate(policy)


@router.post(
    "/retention-policies/{policy_id}/deactivate",
    response_model=RetentionPolicyRead,
)
def deactivate_retention_policy(
    policy_id: str,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_role("administrator")),
):
    service = RetentionPolicyService()
    policy = service.get_policy(db, policy_id)
    if policy is None:
        raise APIError(404, "not_found", "Retention policy not found.")
    service.deactivate_policy(db, policy)
    db.commit()
    db.refresh(policy)
    return RetentionPolicyRead.model_validate(policy)


@router.post(
    "/retention-policies/{policy_id}/revoke",
    response_model=RetentionPolicyRead,
)
def revoke_retention_policy(
    policy_id: str,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_role("administrator")),
):
    service = RetentionPolicyService()
    policy = service.get_policy(db, policy_id)
    if policy is None:
        raise APIError(404, "not_found", "Retention policy not found.")
    service.revoke_policy(db, policy)
    db.commit()
    db.refresh(policy)
    return RetentionPolicyRead.model_validate(policy)


@router.post(
    "/retention-policies/evaluate",
    response_model=list[RetentionDryRunReport],
)
def evaluate_retention_policies(
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_role("administrator")),
):
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    reports = evaluate_all(db, now)
    return [RetentionDryRunReport(**r) for r in reports]


@router.post(
    "/retention-policies/{policy_id}/evaluate",
    response_model=RetentionDryRunReport,
)
def evaluate_retention_policy(
    policy_id: str,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_role("administrator")),
):
    from datetime import datetime, timezone

    service = RetentionPolicyService()
    policy = service.get_policy(db, policy_id)
    if policy is None:
        raise APIError(404, "not_found", "Retention policy not found.")
    now = datetime.now(timezone.utc)
    if not is_policy_eligible(policy, now):
        raise APIError(
            409, "conflict",
            "Retention policy is not eligible for evaluation.",
        )
    report = evaluate_policy(db, policy, now)
    return RetentionDryRunReport(**report)
