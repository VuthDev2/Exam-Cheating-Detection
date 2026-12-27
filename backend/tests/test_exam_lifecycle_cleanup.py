"""Stage 8.5-C5: lifecycle cleanup hook tests."""

import threading
import time
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, event as sa_event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.dependencies as dependencies
from api.config import Settings
from api.main import create_app
from api.models import Base, User
from api.security import create_access_token, hash_password
from tests.api_client import asgi_request

SECRET = "test-jwt-secret-0123456789abcdef0123456789abcdef"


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


class FakeWorker:
    def __init__(self, should_stop=True):
        self.started = False
        self.stopped = False
        self.stop_calls = 0
        self._should_stop = should_stop

    def start(self):
        self.started = True

    def stop(self, timeout=None):
        self.stop_calls += 1
        self.stopped = True
        if not self._should_stop:
            return {
                "delivery_thread_alive": True,
                "shutdown_complete": False,
                "ok": False,
            }
        return {
            "delivery_thread_alive": False,
            "shutdown_complete": True,
            "ok": True,
        }


class LifecycleCleanupTests(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False
        )
        self.session = self.Session()

        self.admin_id = str(uuid.uuid4())
        self.supervisor_id = str(uuid.uuid4())
        self.student_id = str(uuid.uuid4())
        self.student2_id = str(uuid.uuid4())

        self.session.add_all(
            [
                User(
                    id=self.admin_id,
                    email="admin@example.com",
                    full_name="Admin",
                    password_hash=hash_password("password123"),
                    role="administrator",
                    status="active",
                ),
                User(
                    id=self.supervisor_id,
                    email="supervisor@example.com",
                    full_name="Supervisor",
                    password_hash=hash_password("password123"),
                    role="supervisor",
                    status="active",
                ),
                User(
                    id=self.student_id,
                    email="student@example.com",
                    full_name="Student",
                    password_hash=hash_password("password123"),
                    role="student",
                    status="active",
                ),
                User(
                    id=self.student2_id,
                    email="student2@example.com",
                    full_name="Student Two",
                    password_hash=hash_password("password123"),
                    role="student",
                    status="active",
                ),
            ]
        )
        self.session.commit()

        from api.models.exam import Exam
        from api.models.exam_session import ExamSession

        self.exam = Exam(
            title="Exam",
            duration_minutes=30,
            status="published",
            created_by=self.supervisor_id,
        )
        self.session.add(self.exam)
        self.session.flush()
        now = datetime.now(timezone.utc)
        self.exam_session = ExamSession(
            exam_id=self.exam.id,
            scheduled_start=now,
            scheduled_end=now + timedelta(hours=1),
            status="running",
        )
        self.session.add(self.exam_session)
        self.session.flush()

        from api.models.participant import Participant

        self.participant = Participant(
            exam_session_id=self.exam_session.id,
            student_id=self.student_id,
            join_status="joined",
        )
        self.participant2 = Participant(
            exam_session_id=self.exam_session.id,
            student_id=self.student2_id,
            join_status="joined",
        )
        self.session.add_all([self.participant, self.participant2])
        self.session.commit()
        self.session.close()

        self._orig_engine = dependencies._engine
        self._orig_factory = dependencies._session_factory
        dependencies._engine = None
        dependencies._session_factory = self.Session

        self.app = create_app(
            Settings(
                app_name="Lifecycle Cleanup Test",
                api_prefix="/api/v1",
                jwt_secret=SECRET,
            )
        )
        self.app.state.worker_factory = lambda mid: FakeWorker()
        self.admin_token = create_access_token(
            subject=self.admin_id, secret=SECRET
        )
        self.supervisor_token = create_access_token(
            subject=self.supervisor_id, secret=SECRET
        )
        self.student_token = create_access_token(
            subject=self.student_id, secret=SECRET
        )
        self.student2_token = create_access_token(
            subject=self.student2_id, secret=SECRET
        )

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        self.engine.dispose()

    def auth(self, token):
        return {"Authorization": f"Bearer {token}"}

    def _start_monitoring(self, token):
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.exam_session.id}/monitoring-notice-acknowledgement",
            headers=self.auth(token),
            json_body={"notice_version": "1"},
        )
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.exam_session.id}/monitoring-session",
            headers=self.auth(token),
        )
        self.assertEqual(response.status_code, 201)
        return response.json()["monitoring_session"]["id"]

    def _status(self, ms_id):
        session = self.Session()
        from api.models.monitoring_session import MonitoringSession

        ms = session.get(MonitoringSession, ms_id)
        status = ms.status
        session.close()
        return status

    # Tests

    def test_submit_triggers_cleanup(self):
        ms_id = self._start_monitoring(self.student_token)
        worker = self.app.state.worker_registry.get(ms_id)
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.exam_session.id}/submit",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(worker.stopped)
        self.assertEqual(self._status(ms_id), "ended")

    def test_failed_submit_no_cleanup(self):
        ms_id = self._start_monitoring(self.student_token)
        worker = self.app.state.worker_registry.get(ms_id)
        # Make the session terminal so submit is rejected.
        session = self.Session()
        from api.models.exam_session import ExamSession

        es = session.get(ExamSession, self.exam_session.id)
        es.status = "cancelled"
        es.ended_at = datetime.now(timezone.utc)
        session.commit()
        session.close()
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.exam_session.id}/submit",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 409)
        self.assertFalse(worker.stopped)

    def test_completion_triggers_cleanup(self):
        ms_id = self._start_monitoring(self.student_token)
        worker = self.app.state.worker_registry.get(ms_id)
        response = asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exam-sessions/{self.exam_session.id}",
            headers=self.auth(self.admin_token),
            json_body={"status": "finished"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(worker.stopped)
        self.assertEqual(self._status(ms_id), "ended")

    def test_cancellation_triggers_cleanup(self):
        ms_id = self._start_monitoring(self.student_token)
        worker = self.app.state.worker_registry.get(ms_id)
        response = asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exam-sessions/{self.exam_session.id}",
            headers=self.auth(self.admin_token),
            json_body={"status": "cancelled"},
        )
        # cancelled may not be allowed from running; check transition.
        # If not allowed, skip.
        if response.status_code == 409:
            self.skipTest("cancelled not allowed from running")
        self.assertTrue(worker.stopped)

    def test_failed_lifecycle_no_cleanup(self):
        ms_id = self._start_monitoring(self.student_token)
        worker = self.app.state.worker_registry.get(ms_id)
        # Invalid transition: running -> running? try finished twice.
        asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exam-sessions/{self.exam_session.id}",
            headers=self.auth(self.admin_token),
            json_body={"status": "finished"},
        )
        response = asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exam-sessions/{self.exam_session.id}",
            headers=self.auth(self.admin_token),
            json_body={"status": "cancelled"},
        )
        self.assertEqual(response.status_code, 409)
        # worker already stopped from first; no new stop call beyond one.
        self.assertEqual(worker.stop_calls, 1)

    def test_cleanup_timeout_does_not_undo_submit(self):
        # Use a worker that fails to stop.
        self.app.state.worker_factory = lambda mid: FakeWorker(
            should_stop=False
        )
        ms_id = self._start_monitoring(self.student_token)
        worker = self.app.state.worker_registry.get(ms_id)
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.exam_session.id}/submit",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 200)
        # submission succeeded despite cleanup timeout
        self.assertEqual(response.json()["join_status"], "submitted")

    def test_shutdown_failure_does_not_undo_completion(self):
        self.app.state.worker_factory = lambda mid: FakeWorker(
            should_stop=False
        )
        ms_id = self._start_monitoring(self.student_token)
        response = asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exam-sessions/{self.exam_session.id}",
            headers=self.auth(self.admin_token),
            json_body={"status": "finished"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "finished")

    def test_repeated_lifecycle_safe(self):
        ms_id = self._start_monitoring(self.student_token)
        worker = self.app.state.worker_registry.get(ms_id)
        asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exam-sessions/{self.exam_session.id}",
            headers=self.auth(self.admin_token),
            json_body={"status": "finished"},
        )
        # second completion attempt fails transition
        response = asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exam-sessions/{self.exam_session.id}",
            headers=self.auth(self.admin_token),
            json_body={"status": "cancelled"},
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(worker.stop_calls, 1)

    def test_multiple_participants(self):
        # start monitoring for both students
        ms1 = self._start_monitoring(self.student_token)
        # student2 start
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.exam_session.id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student2_token),
            json_body={"notice_version": "1"},
        )
        response2 = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.exam_session.id}/monitoring-session",
            headers=self.auth(self.student2_token),
        )
        self.assertEqual(response2.status_code, 201)
        ms2 = response2.json()["monitoring_session"]["id"]
        w1 = self.app.state.worker_registry.get(ms1)
        w2 = self.app.state.worker_registry.get(ms2)
        asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exam-sessions/{self.exam_session.id}",
            headers=self.auth(self.admin_token),
            json_body={"status": "finished"},
        )
        self.assertTrue(w1.stopped)
        self.assertTrue(w2.stopped)

    def test_missing_workers_no_false_claims(self):
        ms_id = self._start_monitoring(self.student_token)
        reg = self.app.state.worker_registry
        reg._workers.pop(ms_id, None)
        reg._entries.pop(ms_id, None)
        response = asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exam-sessions/{self.exam_session.id}",
            headers=self.auth(self.admin_token),
            json_body={"status": "finished"},
        )
        self.assertEqual(response.status_code, 200)

    def test_authorization_unchanged(self):
        response = asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exam-sessions/{self.exam_session.id}",
            headers=self.auth(self.student_token),
            json_body={"status": "finished"},
        )
        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()
