"""Append-only audit log for sensitive monitoring-data access.

Records who accessed or acted on monitoring records, what
operation occurred, which record was affected, when it happened,
and whether the operation succeeded or was denied.
"""

from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from api.models.base import (
    Base, created_at_column, uuid_pk, uuid_type
)


class MonitoringDataAccessAudit(Base):
    __tablename__ = "monitoring_data_access_audits"

    id: Mapped[str] = uuid_pk()
    occurred_at: Mapped[datetime] = created_at_column()
    actor_user_id: Mapped[str | None] = mapped_column(
        uuid_type(), nullable=True
    )
    actor_role: Mapped[str | None] = mapped_column(
        String, nullable=True
    )
    action: Mapped[str] = mapped_column(String, nullable=False)
    target_resource_type: Mapped[str] = mapped_column(
        String, nullable=False
    )
    target_resource_id: Mapped[str] = mapped_column(
        String, nullable=False
    )
    outcome: Mapped[str] = mapped_column(String, nullable=False)
    reason: Mapped[str | None] = mapped_column(
        String, nullable=True
    )