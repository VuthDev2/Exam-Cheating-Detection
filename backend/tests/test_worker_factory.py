"""Stage 8.4-L2: worker factory infrastructure tests."""

import unittest
import uuid
from unittest.mock import MagicMock

from sqlalchemy import create_engine, event as sa_event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.dependencies as dependencies
from api.config import Settings
from api.main import create_app
from api.models import Base
from api.worker_factory import create_monitoring_worker, get_worker_factory
from monitoring.session_event_worker import WorkerState
from monitoring.monitoring_engine import MonitoringEngine


def make_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @sa_event.listens_for(engine, "connect")
    def _fk(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine


class SessionFactoryProviderTests(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False
        )
        self._orig_factory = dependencies._session_factory
        dependencies._session_factory = self.Session

    def tearDown(self):
        dependencies._session_factory = self._orig_factory
        self.engine.dispose()

    def test_provider_returns_cached_factory(self):
        factory = dependencies.get_session_factory()
        self.assertIs(factory, self.Session)

    def test_provider_sessions_are_independent(self):
        factory = dependencies.get_session_factory()
        first = factory()
        second = factory()
        self.assertIsNot(first, second)
        first.close()
        second.close()


class WorkerFactoryTests(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False
        )
        self._orig_factory = dependencies._session_factory
        dependencies._session_factory = self.Session

        self.app = create_app(
            Settings(
                app_name="Worker Factory Test",
                api_prefix="/api/v1",
                jwt_secret="secret",
            )
        )

    def tearDown(self):
        dependencies._session_factory = self._orig_factory
        self.engine.dispose()

    def test_factory_constructs_without_starting(self):
        worker = create_monitoring_worker(
            "11111111-1111-4111-8111-111111111111",
            session_factory=self.Session,
        )
        self.assertEqual(worker.state, WorkerState.CREATED)
        self.assertIsNone(worker._delivery_thread)

    def test_factory_uses_supplied_session_factory(self):
        worker = create_monitoring_worker(
            "11111111-1111-4111-8111-111111111111",
            session_factory=self.Session,
        )
        self.assertIsNotNone(worker)
        self.assertEqual(worker.monitoring_session_id,
                         "11111111-1111-4111-8111-111111111111")

    def test_factory_does_not_open_webcam(self):
        # Construction must not require cv2.VideoCapture.
        worker = create_monitoring_worker(
            str(uuid.uuid4()),
            session_factory=self.Session,
        )
        self.assertIsInstance(worker.engine, MonitoringEngine)

    def test_fake_factory_injection(self):
        fake_factory = MagicMock()
        self.app.state.worker_factory = fake_factory
        resolved = get_worker_factory(
            type("Req", (), {"app": self.app})()
        )
        self.assertIs(resolved, fake_factory)

    def test_factory_shares_object_detector_across_workers(self):
        from monitoring.face_detector import SharedFaceDetector
        from monitoring.object_detector import SharedObjectDetector

        w1 = create_monitoring_worker(
            str(uuid.uuid4()),
            session_factory=self.Session,
        )
        w2 = create_monitoring_worker(
            str(uuid.uuid4()),
            session_factory=self.Session,
        )
        self.assertIsInstance(w1.engine.object_detector, SharedObjectDetector)
        self.assertIs(w1.engine.object_detector, w2.engine.object_detector)
        self.assertIsInstance(w1.engine.face_detector, SharedFaceDetector)
        self.assertIs(w1.engine.face_detector, w2.engine.face_detector)
        # Closing one engine must not close the underlying shared detectors
        w1.engine.close()
        self.assertFalse(w2.engine.object_detector._inner._closed)
        self.assertFalse(w2.engine.face_detector._closed)
        w2.engine.close()


if __name__ == "__main__":
    unittest.main()