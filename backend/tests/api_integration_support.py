"""Shared helpers for isolated FastAPI integration tests."""

import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.config import Settings
from api.models.base import Base
from api.dependencies import get_db
from api.main import create_app
from api.models.exam_session_supervisor import ExamSessionSupervisor
from api.models.user import User
from api.security import hash_password
from api.worker_registry import WorkerRegistry


class FakeWorker:
    def __init__(self):
        self.started = False
        self.stopped = False
        self._alive = False

    def start(self):
        self.started = True
        self._alive = True

    def stop(self, timeout=None):
        self.stopped = True
        self._alive = False
        return {
            "delivery_thread_alive": False,
            "shutdown_complete": True,
            "ok": True,
        }

    def submit_frame(self, frame):
        """Return a deterministic synthetic observation (test data only).

        This does not perform face detection, pose estimation, or any
        image processing. The ``frame`` argument is accepted and
        ignored. The returned dictionary matches the structure produced
        by ``MonitoringEngine.process_frame`` so endpoint and frontend
        contracts remain valid in tests.
        """
        return {
            "face_count": 1,
            "head_pose": None,
            "gaze": None,
            "mouth": None,
            "calibration": {
                "state": "IDLE",
                "samples": 0,
                "required": 30,
                "remaining": 30,
                "calibrated": False,
            },
                        "recorded_events": [],
        }

    @property
    def thread(self):
        owner = self

        class Thread:
            def is_alive(self):
                return owner._alive

        return Thread()

def make_test_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return engine


def make_settings():
    return Settings(
        app_name="Test App",
        environment="development",
        api_prefix="/api/v1",
        debug=False,
        database_url="sqlite://",
        jwt_secret="test-jwt-secret-at-least-32-characters",
        jwt_algorithm="HS256",
        jwt_access_token_expire_minutes=60,
        worker_watchdog_interval_seconds=3600,
        monitoring_frame_max_bytes=2 * 1024 * 1024,
    )


def seed_user(session, *, email, password, role, status="active"):
    user = User(
        id=str(uuid.uuid4()),
        email=email,
        full_name=email.split("@")[0].title(),
        password_hash=hash_password(password),
        role=role,
        status=status,
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def seed_supervisor_assignment(
    session,
    *,
    exam_session_id,
    supervisor_id,
    assigned_by=None,
):
    """Insert one active assignment row directly for a test fixture."""
    row = ExamSessionSupervisor(
        id=str(uuid.uuid4()),
        exam_session_id=exam_session_id,
        supervisor_id=supervisor_id,
        assigned_by=assigned_by,
        assigned_at=datetime.now(timezone.utc),
    )
    session.add(row)
    session.commit()
    return row


class ApiIntegrationTestBase:
    """Mixin for unittest.TestCase classes."""

    def setUp(self):
        self.engine = make_test_engine()
        self.session_factory = sessionmaker(
            bind=self.engine, expire_on_commit=False
        )
        self.settings = make_settings()
        self.app = create_app(self.settings)
        self.app.state.worker_registry = WorkerRegistry()
        self.app.state.worker_factory = lambda monitoring_session_id, **kwargs: FakeWorker()

        # Patch session factory references used outside FastAPI deps.
        import api.dependencies as deps
        import api.routers.exam_sessions as exam_sessions_router
        import api.routers.monitoring_sessions as monitoring_router

        self._original_get_session_factory = deps.get_session_factory
        factory = lambda: self.session_factory
        deps.get_session_factory = factory
        exam_sessions_router.get_session_factory = factory
        monitoring_router.get_session_factory = factory

        def override_get_db():
            session = self.session_factory()
            try:
                yield session
            finally:
                session.close()

        self.app.dependency_overrides[get_db] = override_get_db

        from fastapi.testclient import TestClient

        self.client = TestClient(self.app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        from api.dependencies import get_db

        self.app.dependency_overrides.pop(get_db, None)

        import api.dependencies as deps
        import api.routers.exam_sessions as exam_sessions_router
        import api.routers.monitoring_sessions as monitoring_router

        deps.get_session_factory = self._original_get_session_factory
        exam_sessions_router.get_session_factory = self._original_get_session_factory
        monitoring_router.get_session_factory = self._original_get_session_factory

        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    @contextmanager
    def as_user(self, email, password):
        response = self.client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
        )
        self.assertEqual(response.status_code, 200)
        token = response.json()["access_token"]
        previous = self.client.headers.get("Authorization")
        self.client.headers.update({"Authorization": f"Bearer {token}"})
        try:
            yield token
        finally:
            if previous is None:
                self.client.headers.pop("Authorization", None)
            else:
                self.client.headers["Authorization"] = previous

    def login(self, email, password):
        response = self.client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
        )
        self.assertEqual(response.status_code, 200, response.text)
        token = response.json()["access_token"]
        self.client.headers.update({"Authorization": f"Bearer {token}"})
        return token
