"""FastAPI entry point for the online exam monitoring platform.

Importing this module creates the application only. It does not
build monitoring engines, initialize detectors, open a webcam,
or start any monitoring session. Sessions arrive in later stages.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from api.config import Settings, settings
from api.database import DatabaseNotConfiguredError
from api.dependencies import get_session_factory, shutdown_database
from api.services.monitoring_session_service import (
    reconcile_stale_monitoring_sessions,
)
from api.services.monitoring_session_status_service import (
    update_monitoring_session_status,
)
from api.worker_factory import create_monitoring_worker
from api.worker_registry import WorkerRegistry
from api.errors import register_error_handlers
from api.routers import auth, exam_sessions, exams, health, monitoring_sessions, retention_policies, users


logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app):
    """Own worker and database cleanup for the application lifetime."""
    if not hasattr(app.state, "worker_registry"):
        app.state.worker_registry = WorkerRegistry()
    if not hasattr(app.state, "worker_factory"):
        app.state.worker_factory = (
            lambda monitoring_session_id, **worker_options: (
                create_monitoring_worker(
                    monitoring_session_id, **worker_options
                )
            )
        )

    registry = app.state.worker_registry

    def handle_worker_failure(report):
        try:
            session_factory = get_session_factory()
        except DatabaseNotConfiguredError:
            return None
        return update_monitoring_session_status(
            session_factory,
            monitoring_session_id=report.get(
                "monitoring_session_id"
            ),
            worker_instance_id=report.get(
                "worker_instance_id"
            ),
            worker_generation=report.get(
                "worker_generation"
            ),
            expected_statuses=(
                "connecting",
                "calibrating",
                "monitoring",
                "failed",
            ),
            new_status="failed",
        )

    registry.set_failure_handler(handle_worker_failure)

    try:
        session_factory = get_session_factory()
    except DatabaseNotConfiguredError:
        logger.debug(
            "Database not configured; skipping monitoring session "
            "reconciliation."
        )
    else:
        logger.info("Monitoring session reconciliation started.")
        result = reconcile_stale_monitoring_sessions(
            session_factory, registry
        )
        logger.info(
            "Monitoring session reconciliation completed: "
            "identified=%s disconnected=%s",
            result["identified"], result["disconnected"],
        )

    interval = getattr(
        app.state, "settings", None
    )
    interval_seconds = 5.0
    if interval is not None:
        interval_seconds = getattr(
            interval, "worker_watchdog_interval_seconds", 5.0
        )
    watchdog = registry.start_watchdog(
        interval_seconds=interval_seconds
    )
    app.state.worker_watchdog = watchdog
    app.state.watchdog = watchdog
    logger.info("Worker watchdog started.")

    try:
        yield
    finally:
        registry = getattr(app.state, "worker_registry", None)
        if registry is not None:
            registry.mark_shutting_down()
        watchdog = getattr(app.state, "worker_watchdog", None)
        if watchdog is None and registry is not None:
            watchdog = getattr(registry, "watchdog", None)
        if watchdog is not None:
            cleanly = watchdog.stop(timeout=5.0)
            if not cleanly:
                logger.warning(
                    "Worker watchdog did not stop within timeout."
                )
        if registry is not None:
            result = registry.shutdown_all(timeout=5.0)
            if not result.all_stopped:
                raise RuntimeError(
                    "worker shutdown failed: "
                    + ", ".join(result.failed)
                )
        shutdown_database()


def create_app(app_settings=None):
    """Build one FastAPI application from explicit settings.

    Tests can pass a Settings value without changing module
    globals. The default module-level ``app`` uses the
    environment settings.
    """
    current = app_settings if app_settings is not None else settings
    # Fail fast on invalid production configuration instead of
    # accepting requests with an unsafe or missing secret.
    current.validate()
    application = FastAPI(
        title=current.app_name,
        debug=current.debug,
        lifespan=lifespan,
    )
    application.state.settings = current
    application.state.worker_registry = WorkerRegistry()
    application.state.worker_factory = (
        lambda monitoring_session_id, **worker_options: (
            create_monitoring_worker(
                monitoring_session_id, **worker_options
            )
        )
    )
    register_error_handlers(application)
    application.add_middleware(FrameBodyGuardMiddleware)
    if current.cors_allowed_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=list(current.cors_allowed_origins),
            allow_credentials=False,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    application.include_router(health.router, prefix=current.api_prefix)
    application.include_router(auth.router, prefix=current.api_prefix)
    application.include_router(users.router, prefix=current.api_prefix)
    application.include_router(exams.router, prefix=current.api_prefix)
    application.include_router(
        exam_sessions.router, prefix=current.api_prefix
    )
    application.include_router(
        monitoring_sessions.router, prefix=current.api_prefix
    )
    application.include_router(
        retention_policies.router, prefix=current.api_prefix
    )
    return application


class FrameBodyGuardMiddleware(BaseHTTPMiddleware):
    """Narrow body-size guard for the monitoring frame endpoint."""

    async def dispatch(self, request, call_next):
        path = request.url.path
        if (
            request.method == "POST"
            and "/monitoring-sessions/" in path
            and path.endswith("/frame")
        ):
            settings_obj = getattr(
                request.app.state, "settings", None
            )
            limit = 2 * 1024 * 1024
            if settings_obj is not None:
                limit = getattr(
                    settings_obj,
                    "monitoring_frame_max_bytes",
                    limit,
                )
            max_body = int(limit) + 64 * 1024

            content_length = request.headers.get("content-length")
            if content_length is not None:
                try:
                    declared = int(content_length)
                except (TypeError, ValueError):
                    declared = None
                if declared is not None and declared > max_body:
                    return JSONResponse(
                        status_code=413,
                        content={
                            "error": {
                                "code": "payload_too_large",
                                "message": (
                                    "Request body exceeds the "
                                    "allowed size."
                                ),
                                "details": None,
                            }
                        },
                    )

            body = await request.body()
            if len(body) > max_body:
                return JSONResponse(
                    status_code=413,
                    content={
                        "error": {
                            "code": "payload_too_large",
                            "message": (
                                "Request body exceeds the "
                                "allowed size."
                            ),
                            "details": None,
                        }
                    },
                )

        return await call_next(request)


app = create_app()
