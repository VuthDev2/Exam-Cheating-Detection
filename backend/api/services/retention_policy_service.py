"""Retention policy configuration service.

This service manages policy metadata only. It never deletes
records and never assigns default retention durations.
"""

from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.errors import APIError
from api.models.retention_policy import RetentionPolicy


class RetentionPolicyService:
    @staticmethod
    def list_policies(db: Session) -> list[RetentionPolicy]:
        return (
            db.query(RetentionPolicy)
            .order_by(RetentionPolicy.created_at.desc())
            .all()
        )

    @staticmethod
    def get_policy(db: Session, policy_id: str) -> RetentionPolicy | None:
        return db.get(RetentionPolicy, policy_id)

    @staticmethod
    def create_policy(
        db: Session,
        *,
        record_category: str,
        retention_duration_days: int | None,
        policy_version: str,
        legal_hold_supported: bool,
        created_by: str | None,
    ) -> RetentionPolicy:
        row = RetentionPolicy(
            record_category=record_category,
            retention_duration_days=retention_duration_days,
            policy_version=policy_version,
            legal_hold_supported=legal_hold_supported,
            created_by=created_by,
            approval_status="draft",
            active=False,
        )
        db.add(row)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            raise APIError(
                409, "conflict",
                "A policy with this category and version already exists.",
            )
        return row

    @staticmethod
    def update_policy(
        db: Session, policy: RetentionPolicy, **fields
    ) -> RetentionPolicy:
        if policy.approval_status != "draft":
            raise APIError(
                409, "conflict",
                "Only draft policies can be modified.",
            )
        if policy.active:
            raise APIError(
                409, "conflict",
                "Active policies cannot be modified.",
            )
        for key, value in fields.items():
            if value is not None or key == "retention_duration_days":
                setattr(policy, key, value)
        db.flush()
        return policy

    @staticmethod
    def approve_policy(
        db: Session,
        policy: RetentionPolicy,
        *,
        approving_authority: str,
        effective_date: datetime | None,
    ) -> RetentionPolicy:
        if policy.approval_status != "draft":
            raise APIError(
                409, "conflict",
                "Only draft policies can be approved.",
            )
        if policy.retention_duration_days is None:
            raise APIError(
                422, "validation_error",
                "Cannot approve a policy without a retention duration.",
            )
        policy.approval_status = "approved"
        policy.approving_authority = approving_authority
        policy.effective_date = (
            effective_date or datetime.now(timezone.utc)
        )
        db.flush()
        return policy

    @staticmethod
    def revoke_policy(
        db: Session, policy: RetentionPolicy
    ) -> RetentionPolicy:
        if policy.active:
            raise APIError(
                409, "conflict",
                "Deactivate the policy before revoking it.",
            )
        if policy.approval_status == "revoked":
            raise APIError(
                409, "conflict",
                "Policy is already revoked.",
            )
        policy.approval_status = "revoked"
        db.flush()
        return policy

    @staticmethod
    def activate_policy(
        db: Session, policy: RetentionPolicy
    ) -> RetentionPolicy:
        if policy.approval_status != "approved":
            raise APIError(
                409, "conflict",
                "Only approved policies can be activated.",
            )
        if policy.retention_duration_days is None:
            raise APIError(
                422, "validation_error",
                "Cannot activate a policy without a retention duration.",
            )
        if policy.effective_date is not None:
            effective = policy.effective_date
            if effective.tzinfo is None:
                effective = effective.replace(tzinfo=timezone.utc)
            if effective > datetime.now(timezone.utc):
                raise APIError(
                    409, "conflict",
                    "Policy is not yet effective.",
                )
        # Deactivate other active policies in same category.
        others = (
            db.query(RetentionPolicy)
            .filter(
                RetentionPolicy.record_category == policy.record_category,
                RetentionPolicy.active.is_(True),
                RetentionPolicy.id != policy.id,
            )
            .all()
        )
        for other in others:
            other.active = False
        policy.active = True
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            raise APIError(
                409, "conflict",
                "Another policy in this category is already active.",
            )
        return policy

    @staticmethod
    def deactivate_policy(
        db: Session, policy: RetentionPolicy
    ) -> RetentionPolicy:
        policy.active = False
        db.flush()
        return policy
