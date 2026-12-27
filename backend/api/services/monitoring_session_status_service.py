"""Worker-owned monitoring-session status synchronization.

This service performs conditional database updates. It never reuses
a caller's session. Each call owns its session, transaction, and
cleanup. Worker threads use it to report lifecycle changes without
blocking on request transactions.
"""

import time
from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import update
from sqlalchemy.exc import (
    DBAPIError,
    InterfaceError,
    OperationalError,
)
from sqlalchemy.orm import Session

from api.models.monitoring_session import MonitoringSession
from api.services.monitoring_session_service import (
    MONITORING_STATUS_TRANSITIONS,
)


class StatusUpdateResult(str, Enum):
    SUCCESS = "success"
    STALE = "stale"
    INVALID_TRANSITION = "invalid_transition"
    NOT_FOUND = "not_found"
    FAILED = "failed"


def _is_transient(error):
    if isinstance(error, (OperationalError, InterfaceError)):
        return True
    if isinstance(error, DBAPIError):
        orig = getattr(error, "orig", None)
        sqlstate = None
        if orig is not None:
            sqlstate = getattr(orig, "sqlstate", None) or getattr(
                orig, "pgcode", None
            )
        return sqlstate in {
            "40001",
            "40P01",
            "08000",
            "08003",
            "08006",
            "08001",
            "08004",
            "57P03",
            "53300",
        }
    return False


def update_monitoring_session_status(
    session_factory,
    *,
    monitoring_session_id,
    worker_instance_id,
    worker_generation,
    expected_statuses,
    new_status,
    calibration_status=None,
    max_attempts=3,
    retry_delays=(0.1, 0.5),
):
    """Update one monitoring session when the worker still owns it.

    Returns a StatusUpdateResult value. Transient database errors are
    retried. Permanent validation and transition errors are not.
    """
    if not isinstance(expected_statuses, (list, tuple, set)):
        return StatusUpdateResult.FAILED
    expected = tuple(expected_statuses)
    if not expected or worker_instance_id is None:
        return StatusUpdateResult.FAILED
    if new_status not in MONITORING_STATUS_TRANSITIONS:
        return StatusUpdateResult.INVALID_TRANSITION

    for attempt in range(max(1, int(max_attempts))):
        session = None
        try:
            session = session_factory()
            current = session.get(
                MonitoringSession, monitoring_session_id
            )
            if current is None:
                return StatusUpdateResult.NOT_FOUND
            if (
                current.worker_instance_id != worker_instance_id
                or int(current.worker_generation or 0)
                != int(worker_generation or 0)
            ):
                return StatusUpdateResult.STALE
            if current.status == new_status:
                if calibration_status is not None:
                    current.calibration_status = calibration_status
                    session.commit()
                return StatusUpdateResult.SUCCESS
            if current.status not in expected:
                return StatusUpdateResult.INVALID_TRANSITION
            if new_status not in MONITORING_STATUS_TRANSITIONS.get(
                current.status, set()
            ):
                return StatusUpdateResult.INVALID_TRANSITION

            values = {"status": new_status}
            if new_status == "ended" and current.ended_at is None:
                values["ended_at"] = datetime.now(timezone.utc)
            if calibration_status is not None:
                values["calibration_status"] = calibration_status
            result = session.execute(
                update(MonitoringSession)
                .where(MonitoringSession.id == monitoring_session_id)
                .where(
                    MonitoringSession.worker_instance_id
                    == worker_instance_id
                )
                .where(
                    MonitoringSession.worker_generation
                    == worker_generation
                )
                .where(MonitoringSession.status.in_(expected))
                .values(**values)
            )
            session.commit()
            if result.rowcount == 1:
                return StatusUpdateResult.SUCCESS
            # Another writer changed the row after our read.
            refreshed = session.get(
                MonitoringSession, monitoring_session_id
            )
            if refreshed is None:
                return StatusUpdateResult.NOT_FOUND
            if (
                refreshed.worker_instance_id != worker_instance_id
                or int(refreshed.worker_generation or 0)
                != int(worker_generation or 0)
            ):
                return StatusUpdateResult.STALE
            if refreshed.status == new_status:
                return StatusUpdateResult.SUCCESS
            return StatusUpdateResult.INVALID_TRANSITION
        except Exception as error:
            if session is not None:
                try:
                    session.rollback()
                except Exception:
                    pass
            if (
                attempt < max_attempts - 1
                and _is_transient(error)
            ):
                delay = 0.0
                if attempt < len(retry_delays):
                    delay = float(retry_delays[attempt])
                if delay > 0:
                    time.sleep(delay)
                continue
            return StatusUpdateResult.FAILED
        finally:
            if session is not None:
                try:
                    session.close()
                except Exception:
                    pass
    return StatusUpdateResult.FAILED
