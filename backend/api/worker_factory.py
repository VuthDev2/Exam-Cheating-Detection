"""Dedicated factory for monitoring-session workers (Stage 8.4-L2).

This module builds a ``SessionEventWorker`` without starting it. It
never opens a webcam, starts WebRTC, or starts a worker. It reuses
the application session factory so worker delivery sessions stay
independent from request sessions.
"""

from monitoring.session_event_worker import (
    SqlAlchemyPersistenceAdapter,
    build_session_worker,
)

from api.dependencies import get_session_factory


def create_monitoring_worker(
    monitoring_session_id,
    *,
    session_factory=None,
    **worker_options,
):
    """Build one worker for a monitoring session.

    The worker is returned in the created state. Callers (usually
    ``WorkerRegistry.start_worker``) own ``start()``.
    """
    if session_factory is None:
        session_factory = get_session_factory()

    if "object_detector" not in worker_options:
        from monitoring.object_detector import get_shared_object_detector

        worker_options["object_detector"] = get_shared_object_detector()

    if "face_detector" not in worker_options:
        from monitoring.face_detector import get_shared_face_detector

        worker_options["face_detector"] = get_shared_face_detector()

    adapter = SqlAlchemyPersistenceAdapter(session_factory)
    return build_session_worker(
        monitoring_session_id=monitoring_session_id,
        adapter=adapter,
        **worker_options,
    )


def get_worker_factory(request):
    """Return the worker factory configured for one application."""
    factory = getattr(request.app.state, "worker_factory", None)
    if callable(factory):
        return factory

    def default_factory(monitoring_session_id):
        return create_monitoring_worker(monitoring_session_id)

    return default_factory