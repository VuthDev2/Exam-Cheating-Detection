"""FastAPI entry point for the online exam monitoring platform.

Importing this module creates the application only. It does not
build monitoring engines, initialize detectors, open a webcam,
or start any monitoring session. Sessions arrive in later stages.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.config import Settings, settings
from api.dependencies import shutdown_database
from api.worker_factory import create_monitoring_worker
from api.worker_registry import WorkerRegistry
from api.errors import register_error_handlers
from api.routers import auth, exam_sessions, exams, health, monitoring_sessions, users


@asynccontextmanager
async def lifespan(app):
    """Own worker and database cleanup for the application lifetime."""
    if not hasattr(app.state, "worker_registry"):
        app.state.worker_registry = WorkerRegistry()
    if not hasattr(app.state, "worker_factory"):
        app.state.worker_factory = (
            lambda monitoring_session_id: create_monitoring_worker(
                monitoring_session_id
            )
        )
    try:
        yield
    finally:
        registry = getattr(app.state, "worker_registry", None)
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
    application = FastAPI(
        title=current.app_name,
        debug=current.debug,
        lifespan=lifespan,
    )
    application.state.settings = current
    application.state.worker_registry = WorkerRegistry()
    application.state.worker_factory = (
        lambda monitoring_session_id: create_monitoring_worker(
            monitoring_session_id
        )
    )
    register_error_handlers(application)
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
    return application


app = create_app()
