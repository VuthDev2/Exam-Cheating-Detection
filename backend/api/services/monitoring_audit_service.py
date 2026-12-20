"""Append-only audit logging for sensitive monitoring-data access."""

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from api.models.monitoring_data_access_audit import (
    MonitoringDataAccessAudit,
)


class MonitoringAuditService:
    @staticmethod
    def record(
        db: Session,
        *,
        actor_user_id: str | None,
        actor_role: str | None,
        action: str,
        target_resource_type: str,
        target_resource_id: str,
        outcome: str,
        reason: str | None = None,
    ) -> MonitoringDataAccessAudit:
        row = MonitoringDataAccessAudit(
            occurred_at=datetime.now(timezone.utc),
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            action=action,
            target_resource_type=target_resource_type,
            target_resource_id=target_resource_id,
            outcome=outcome,
            reason=reason,
        )
        db.add(row)
        db.flush()
        return row