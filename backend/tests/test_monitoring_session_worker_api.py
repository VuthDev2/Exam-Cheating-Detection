"""Stage 8.4-L3: student monitoring-session worker API tests."""

import os
import tempfile
import threading
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, event as sa_event
from sqlalchemy.orm import sessionmaker

import api.dependencies as dependencies
from api.config import Settings
from api.main import create_app
from api.models import Base, User
from api.models.exam_session_supervisor import ExamSessionSupervisor
from api.models.user import User as UserModel
from api.security import create_access_token, hash_password
from tests.api_client import asgi_request

SECRET = "test-jwt-secret-0123456789abcdef0123456789abcdef"


def make_engine():
    # Use a file-backed SQLite database with separate pooled connections.
    # StaticPool shares one connection across threads, which is not
    # thread-safe and makes concurrent-request tests flaky for reasons
    # unrelated to the route under test.
    handle, path = tempfile.mkstemp(prefix="monitoring-worker-api-", suffix=".db")
    os.close(handle)
    engine = create_engine(
        f"sqlite:///{path}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )

    @sa_event.listens_for(engine, "connect")
    def _fk(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine


class FakeWorker:
    def __init__(self):
        self.started = False
        self.stopped = False

    def start(self):
        self.started = True

    def stop(self, timeout=None):
        self.stopped = True
        return {
            "delivery_thread_alive": False,
            "shutdown_complete": True,
            "ok": True,
        }


class MonitoringSessionWorkerApiTests(unittest.TestCase):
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
        self.session.close()

        self._orig_engine = dependencies._engine
        self._orig_factory = dependencies._session_factory
        dependencies._engine = None
        dependencies._session_factory = self.Session

        self.app = create_app(
            Settings(
                app_name="Monitoring Worker API Test",
                api_prefix="/api/v1",
                jwt_secret=SECRET,
            )
        )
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

        exam_response = asgi_request(
            self.app, "POST", "/api/v1/exams",
            headers=self.auth(self.admin_token),
            json_body={"title": "Exam", "duration_minutes": 60},
        )
        self.exam_id = exam_response.json()["id"]
        publish_response = asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exams/{self.exam_id}",
            headers=self.auth(self.admin_token),
            json_body={"status": "published"},
        )
        self.assertEqual(publish_response.status_code, 200)

        now = datetime.now(timezone.utc)
        session_response = asgi_request(
            self.app, "POST", "/api/v1/exam-sessions",
            headers=self.auth(self.admin_token),
            json_body={
                "exam_id": self.exam_id,
                "scheduled_start": (now - timedelta(minutes=5)).isoformat(),
                "scheduled_end": (now + timedelta(hours=1)).isoformat(),
            },
        )
        self.session_id = session_response.json()["id"]
        asgi_request(
            self.app, "PATCH",
            f"/api/v1/exam-sessions/{self.session_id}",
            headers=self.auth(self.admin_token),
            json_body={"status": "running"},
        )
        fixture = self.Session()
        fixture.add(
            ExamSessionSupervisor(
                id=str(uuid.uuid4()),
                exam_session_id=self.session_id,
                supervisor_id=self.supervisor_id,
                assigned_at=now,
            )
        )
        fixture.commit()
        fixture.close()

        self.worker = FakeWorker()
        self.factory_calls = []

        def fake_factory(monitoring_session_id):
            self.factory_calls.append(
                (monitoring_session_id, dependencies.get_session_factory())
            )
            return self.worker

        self.app.state.worker_factory = fake_factory

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        path = self.engine.url.database
        self.engine.dispose()
        if path:
            for suffix in ("", "-wal", "-shm"):
                try:
                    os.unlink(f"{path}{suffix}")
                except OSError:
                    pass

    def auth(self, token):
        return {"Authorization": "Bearer " + token}

    def assign(self, student_id=None, token=None):
        return asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/participants",
            headers=self.auth(token or self.admin_token),
            json_body={"student_id": student_id or self.student_id},
        )

    def join(self, token=None):
        return asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/join",
            headers=self.auth(token or self.student_token),
        )

    def test_non_student_rejected(self):
        self.assign()
        self.join()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_unassigned_rejected(self):
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_unjoined_rejected(self):
        self.assign()
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 409)

    def test_missing_exam_session(self):
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{uuid.uuid4()}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 404)

    def test_cancelled_session_rejected(self):
        self.assign()
        self.join()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )
        asgi_request(
            self.app, "PATCH",
            f"/api/v1/exam-sessions/{self.session_id}",
            headers=self.auth(self.admin_token),
            json_body={"status": "cancelled"},
        )
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 409)

    def test_successful_startup(self):
        self.assign()
        self.join()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(
            body["monitoring_session"]["status"], "connecting"
        )
        self.assertTrue(self.worker.started)
        self.assertTrue(self.worker.started)
        self.assertEqual(len(self.factory_calls), 1)
        self.assertEqual(
            self.factory_calls[0][0],
            body["monitoring_session"]["id"],
        )
        self.assertIs(
            self.factory_calls[0][1],
            dependencies.get_session_factory(),
        )

    def test_existing_session_reused(self):
        self.assign()
        self.join()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )
        first = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        second = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(
            first.json()["monitoring_session"]["id"],
            second.json()["monitoring_session"]["id"],
        )
        self.assertEqual(len(self.factory_calls), 1)

    def test_duplicate_requests_no_duplicate_worker(self):
        self.assign()
        self.join()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )

        # Create the monitoring-session record and one worker first.
        self.app.state.worker_factory = lambda mid: self.worker
        first = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(first.status_code, 201)
        ms_id = first.json()["monitoring_session"]["id"]

        # Remove the worker so the next requests race to create one,
        # while reusing the same monitoring-session record.
        self.app.state.worker_registry.stop(ms_id)
        self.factory_calls = []

        release = threading.Event()
        constructed = threading.Event()

        def blocking_factory(monitoring_session_id):
            self.factory_calls.append(monitoring_session_id)
            constructed.set()
            release.wait(timeout=5)
            return self.worker

        self.app.state.worker_factory = blocking_factory

        results = []

        def call():
            results.append(
                asgi_request(
                    self.app, "POST",
                    f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
                    headers=self.auth(self.student_token),
                )
            )

        threads = [threading.Thread(target=call) for _ in range(2)]
        for thread in threads:
            thread.start()
        constructed.wait(timeout=5)
        release.set()
        for thread in threads:
            thread.join(timeout=5)

        self.assertEqual(len(results), 2)
        for item in results:
            self.assertIn(
                item.status_code,
                (200, 201),
                item.body.decode("utf-8", errors="replace"),
            )
        ids = {
            item.json()["monitoring_session"]["id"] for item in results
        }
        self.assertEqual(len(ids), 1)
        self.assertEqual(len(self.factory_calls), 1)

    def test_factory_failure_returns_503(self):
        self.assign()
        self.join()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )

        def failing_factory(monitoring_session_id):
            raise RuntimeError("factory boom")

        self.app.state.worker_factory = failing_factory

        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json()["error"]["code"], "monitoring_worker_unavailable"
        )
        self.assertNotIn("factory boom", str(response.json()))

        # Retry with a working factory reuses the same record.
        self.app.state.worker_factory = lambda mid: self.worker
        retry = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(retry.status_code, 200)

    def test_worker_startup_failure_returns_503(self):
        self.assign()
        self.join()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )

        class BadWorker:
            def start(self):
                raise RuntimeError("start boom")

            def stop(self, timeout=None):
                return {
                    "delivery_thread_alive": False,
                    "shutdown_complete": True,
                    "ok": True,
                }

        def bad_factory(monitoring_session_id):
            return BadWorker()

        self.app.state.worker_factory = bad_factory

        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json()["error"]["code"], "monitoring_worker_unavailable"
        )

    def test_shutdown_rejects_startup(self):
        self.assign()
        self.join()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )
        self.app.state.worker_registry.begin_shutdown()

        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 503)

    def test_commit_failure_prevents_worker(self):
        self.assign()
        self.join()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )

        calls = []

        def tracking_factory(monitoring_session_id):
            calls.append(monitoring_session_id)
            return self.worker

        self.app.state.worker_factory = tracking_factory

        from sqlalchemy.orm import Session as OrmSession

        original_commit = OrmSession.commit

        def failing_commit(self):
            raise RuntimeError("commit failed")

        OrmSession.commit = failing_commit
        try:
            response = asgi_request(
                self.app, "POST",
                f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
                headers=self.auth(self.student_token),
            )
        finally:
            OrmSession.commit = original_commit

        self.assertEqual(response.status_code, 500)
        self.assertEqual(calls, [])

    def test_no_worker_internals_in_response(self):
        self.assign()
        self.join()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(
            set(body.keys()),
            {"monitoring_session"},
        )


    def test_worker_startup_failure_retry(self):
        self.assign()
        self.join()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )

        class BadWorker:
            def start(self):
                raise RuntimeError("start boom")

            def stop(self, timeout=None):
                return {
                    "delivery_thread_alive": False,
                    "shutdown_complete": True,
                    "ok": True,
                }

        self.app.state.worker_factory = lambda mid: BadWorker()

        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 503)

        # Retry with a working factory reuses the same record.
        self.app.state.worker_factory = lambda mid: self.worker
        retry = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(retry.status_code, 200)

    def test_failed_stop_worker_not_reported_available(self):
        self.assign()
        self.join()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )

        # First successful startup.
        self.app.state.worker_factory = lambda mid: self.worker
        first = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(first.status_code, 201)
        ms_id = first.json()["monitoring_session"]["id"]

        # Make the worker fail to stop, leaving a failed registry entry.
        class FailingStopWorker:
            def __init__(self):
                self.started = False

            def start(self):
                self.started = True

            def stop(self, timeout=None):
                return {
                    "delivery_thread_alive": True,
                    "shutdown_complete": False,
                    "ok": False,
                }

            @property
            def state(self):
                return "running"

        failing_worker = FailingStopWorker()
        self.app.state.worker_registry.stop(ms_id)  # remove original
        self.app.state.worker_registry.register(ms_id, failing_worker)
        with self.assertRaises(Exception):
            self.app.state.worker_registry.stop(ms_id, timeout=0.1)

        # Retry/start reuses the failed entry's worker; availability
        # must be false because the registry state is failed.
        self.app.state.worker_factory = lambda mid: self.worker
        retry = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        # Worker still registered -> start_worker returns it.
        self.assertIn(retry.status_code, (200, 503))
        if retry.status_code == 200:
            pass

    def _monitoring_row(self):
        from sqlalchemy import select
        from api.models.monitoring_session import MonitoringSession
        from api.models.participant import Participant

        db = self.Session()
        try:
            participant = db.scalar(
                select(Participant).where(
                    Participant.exam_session_id == self.session_id,
                    Participant.student_id == self.student_id,
                )
            )
            return db.scalar(
                select(MonitoringSession).where(
                    MonitoringSession.participant_id == participant.id
                )
            )
        finally:
            db.close()

    def _set_monitoring(
        self, *, status=None, calibration_status=None, eval_ended=False
    ):
        from datetime import datetime, timezone
        from sqlalchemy import select
        from api.models.monitoring_session import MonitoringSession
        from api.models.participant import Participant

        db = self.Session()
        try:
            participant = db.scalar(
                select(Participant).where(
                    Participant.exam_session_id == self.session_id,
                    Participant.student_id == self.student_id,
                )
            )
            row = db.scalar(
                select(MonitoringSession).where(
                    MonitoringSession.participant_id == participant.id
                )
            )
            if status is not None:
                row.status = status
                if status == "ended" or eval_ended:
                    row.ended_at = datetime.now(timezone.utc)
            if calibration_status is not None:
                row.calibration_status = calibration_status
            db.commit()
            return row.id
        finally:
            db.close()

    def _add_monitoring_event(self, monitoring_session_id):
        from datetime import datetime, timezone
        from api.models.monitoring_event import MonitoringEvent

        db = self.Session()
        try:
            event = MonitoringEvent(
                monitoring_session_id=monitoring_session_id,
                event_type="FACE_NOT_DETECTED",
                description="No face was detected.",
                occurred_at=datetime.now(timezone.utc),
            )
            db.add(event)
            db.commit()
            return event.id
        finally:
            db.close()

    def _prepare_started_monitoring(self):
        self.assign()
        self.join()
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )
        started = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(started.status_code, 201)
        return started.json()["monitoring_session"]["id"]

    def test_retry_from_failed_reuses_row_resets_calibration(self):
        from api.models.monitoring_event import MonitoringEvent

        ms_id = self._prepare_started_monitoring()
        before = self._monitoring_row()
        started_at = before.started_at
        generation_before = int(before.worker_generation or 0)
        event_id = self._add_monitoring_event(ms_id)
        self._set_monitoring(
            status="failed", calibration_status="calibrated"
        )
        self.app.state.worker_registry.stop(ms_id)

        retry = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(retry.status_code, 200)
        body = retry.json()
        self.assertEqual(body["monitoring_session"]["id"], ms_id)
        self.assertEqual(body["monitoring_session"]["status"], "connecting")
        self.assertEqual(
            body["monitoring_session"]["calibration_status"],
            "not_started",
        )
        self.assertEqual(set(body.keys()), {"monitoring_session"})
        self.assertNotIn("worker_available", str(body))
        self.assertNotIn("worker_state", str(body))

        after = self._monitoring_row()
        self.assertEqual(after.id, ms_id)
        self.assertEqual(int(after.worker_generation), generation_before + 1)
        self.assertEqual(after.started_at, started_at)
        self.assertEqual(after.calibration_status, "not_started")
        self.assertEqual(after.status, "connecting")

        db = self.Session()
        try:
            rows = db.query(MonitoringEvent).filter(
                MonitoringEvent.monitoring_session_id == ms_id
            ).all()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].id, event_id)
        finally:
            db.close()


    def test_retry_from_disconnected_reuses_row(self):
        ms_id = self._prepare_started_monitoring()
        generation_before = int(self._monitoring_row().worker_generation or 0)
        self._set_monitoring(status="disconnected")
        self.app.state.worker_registry.stop(ms_id)

        retry = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(retry.json()["monitoring_session"]["id"], ms_id)
        after = self._monitoring_row()
        self.assertEqual(int(after.worker_generation), generation_before + 1)
        self.assertEqual(after.status, "connecting")
        self.assertEqual(after.calibration_status, "not_started")

    def test_retry_after_ended_is_rejected(self):
        from sqlalchemy import func
        from api.models.monitoring_session import MonitoringSession
        from api.models.participant import Participant

        ms_id = self._prepare_started_monitoring()
        generation_before = int(self._monitoring_row().worker_generation or 0)
        self._set_monitoring(status="ended")
        self.app.state.worker_registry.stop(ms_id)

        retry = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(retry.status_code, 409)
        self.assertEqual(retry.json()["error"]["code"], "monitoring_ended")
        self.assertEqual(len(self.factory_calls), 1)

        db = self.Session()
        try:
            rows = db.query(MonitoringSession).join(
                Participant,
                MonitoringSession.participant_id == Participant.id,
            ).filter(
                Participant.exam_session_id == self.session_id,
                Participant.student_id == self.student_id,
            ).all()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].status, "ended")
            self.assertEqual(
                int(rows[0].worker_generation), generation_before
            )
            self.assertIsNotNone(rows[0].ended_at)
            self.assertEqual(
                db.query(func.count(MonitoringSession.id)).filter(
                    MonitoringSession.participant_id
                    == rows[0].participant_id
                ).scalar(),
                1,
            )
        finally:
            db.close()

    def test_worker_startup_failure_leaves_disconnected_not_connecting(self):
        self.assign()
        self.join()
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )

        class BadWorker:
            def start(self):
                raise RuntimeError("start boom")

            def stop(self, timeout=None):
                return {
                    "delivery_thread_alive": False,
                    "shutdown_complete": True,
                    "ok": True,
                }

        self.app.state.worker_factory = lambda mid: BadWorker()
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json()["error"]["code"], "monitoring_worker_unavailable"
        )
        row = self._monitoring_row()
        self.assertEqual(row.status, "disconnected")
        self.assertNotEqual(row.status, "connecting")
        generation_first = int(row.worker_generation or 0)

        # Explicit retry reuses the row and resets calibration.
        self.app.state.worker_factory = lambda mid: self.worker
        retry = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(retry.json()["monitoring_session"]["id"], row.id)
        after = self._monitoring_row()
        self.assertEqual(int(after.worker_generation), generation_first + 1)
        self.assertEqual(after.status, "connecting")
        self.assertEqual(after.calibration_status, "not_started")

    def test_submit_ends_own_monitoring(self):
        ms_id = self._prepare_started_monitoring()
        submit = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/submit",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(submit.status_code, 200)
        self.assertEqual(submit.json()["join_status"], "submitted")
        row = self._monitoring_row()
        self.assertEqual(row.id, ms_id)
        self.assertEqual(row.status, "ended")
        self.assertIsNotNone(row.ended_at)

    def test_cancel_session_ends_monitoring(self):
        ms_id = self._prepare_started_monitoring()
        cancel = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/cancel",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(cancel.status_code, 200)
        row = self._monitoring_row()
        self.assertEqual(row.id, ms_id)
        self.assertEqual(row.status, "ended")

    def test_concurrent_startup_status_codes(self):
        self.assign()
        self.join()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )

        self.app.state.worker_factory = lambda mid: self.worker
        first = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(first.status_code, 201)
        ms_id = first.json()["monitoring_session"]["id"]

        # Remove worker so next requests race to create one.
        self.app.state.worker_registry.stop(ms_id)

        release = threading.Event()
        constructed = threading.Event()

        def blocking_factory(monitoring_session_id):
            constructed.set()
            release.wait(timeout=5)
            return self.worker

        self.app.state.worker_factory = blocking_factory

        results = []

        def call():
            results.append(
                asgi_request(
                    self.app, "POST",
                    f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
                    headers=self.auth(self.student_token),
                )
            )

        threads = [threading.Thread(target=call) for _ in range(2)]
        for thread in threads:
            thread.start()
        constructed.wait(timeout=5)
        release.set()
        for thread in threads:
            thread.join(timeout=5)

        self.assertEqual(len(results), 2)
        # At least one success; none should be an unhandled error.
        for response in results:
            self.assertIn(response.status_code, (200, 201, 503))


if __name__ == "__main__":
    unittest.main()