"""Monitoring-session routes facade.

Delegates to focused sub-routers under ``api.routers.monitoring`` while
preserving module-level symbols expected by tests.
"""

from fastapi import APIRouter

from api.dependencies import get_session_factory
from api.routers.monitoring import events_reports, lifecycle, media
from api.routers.monitoring.shared import _worker_availability
from api.services.monitoring_session_status_service import (
    update_monitoring_session_status,
)

router = APIRouter(tags=["monitoring-sessions"])
router.include_router(lifecycle.router)
router.include_router(media.router)
router.include_router(events_reports.router)

__all__ = [
    "router",
    "_worker_availability",
    "get_session_factory",
    "update_monitoring_session_status",
]
