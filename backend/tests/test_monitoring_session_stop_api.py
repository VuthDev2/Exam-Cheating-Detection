"""Stage 8.5-C4D: monitoring session stop API tests."""

import os
import tempfile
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
from api.services.monitoring_session_service import MonitoringSessionService
from api.services.monitoring_session_status_service import (
    update_monitoring_session_status,
)
from tests.api_client import asgi_request

SECRET = "test-jwt-secret-0123456789abcdef0123456789abcdef"


def make_engine():
    # Use a temporary file database so each request gets its own SQLite
    # connection. A shared in-memory StaticPool connection is not safe for
    # concurrent request threads and produces unrelated SQLite InterfaceError
    # failures.
    handle = tempfile.NamedTemporaryFile(
        prefix="monitoring-stop-test-", suffix=".db", delete=False
    )
    path = handle.name
    handle.close()
    engine = create_engine(
        f"sqlite:///{path}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    engine._test_db_path = path

    @sa_event.listens_for(engine, "connect")
    def _fk(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine


class FakeWorker:
    def __init__(self, should_stop=True, thread_alive=False):
        self.started = False
        self.stopped = False
        self.stop_calls = 0
        self._should_stop = should_stop
        self._thread_alive = thread_alive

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
            "delivery_thread_alive": self._thread_alive,
            "shutdown_complete": not self._thread_alive,
            "ok": True,
        }


class MonitoringSessionStopApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False
        )
        self.session = self.Session()

        self.supervisor_id = str(uuid.uuid4())
        self.admin_id = str(uuid.uuid4())
        self.student_id = str(uuid.uuid4())
        self.student2_id = str(uuid.uuid4())

        self.session.add_all(
            [
                User(
                    id=self.supervisor_id,
                    email="supervisor@example.com",
                    full_name="Supervisor",
                    password_hash=hash_password("password123"),
                    role="supervisor",
                    status="active",
                ),
                User(
                    id=self.admin_id,
                    email="admin@example.com",
                    full_name="Admin",
                    password_hash=hash_password("password123"),
                    role="administrator",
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

        # Create an exam managed by the supervisor.
        from api.models.exam import Exam
        from api.models.exam_session import ExamSession
        from api.models.exam_session_supervisor import ExamSessionSupervisor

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
        self.session.add(
            ExamSessionSupervisor(
                id=str(uuid.uuid4()),
                exam_session_id=self.exam_session.id,
                supervisor_id=self.supervisor_id,
                assigned_at=now,
            )
        )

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
                app_name="Stop API Test",
                api_prefix="/api/v1",
                jwt_secret=SECRET,
            )
        )
        self.app.state.worker_factory = lambda mid: FakeWorker()
        self.supervisor_token = create_access_token(
            subject=self.supervisor_id, secret=SECRET
        )
        self.admin_token = create_access_token(
            subject=self.admin_id, secret=SECRET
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
        path = getattr(self.engine, "_test_db_path", None)
        if path and os.path.exists(path):
            try:
                os.unlink(path)
            except OSError:
                pass

    def auth(self, token):
        return {"Authorization": f"Bearer {token}"}

    def _start_session(self, token):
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

    def _register_worker(self, ms_id, worker=None):
        if worker is None:
            worker = FakeWorker()
        reg = self.app.state.worker_registry
        reg._workers.pop(ms_id, None)
        reg._entries.pop(ms_id, None)
        reg.register(ms_id, worker)
        reg._entries[ms_id].state = "running"
        return reg.get(ms_id)

    # Authorization

    def test_student_stops_own(self):
        ms_id = self._start_session(self.student_token)
        self._register_worker(ms_id)
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/stop",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["result"], "stopped")

    def test_student_cannot_stop_other(self):
        ms_id = self._start_session(self.student2_token)
        self._register_worker(ms_id)
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/stop",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_supervisor_managed(self):
        ms_id = self._start_session(self.student_token)
        self._register_worker(ms_id)
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/stop",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 200)

    def test_supervisor_unmanaged(self):
        # Create an exam owned by another supervisor.
        other_supervisor = str(uuid.uuid4())
        self.session = self.Session()
        self.session.add(
            User(
                id=other_supervisor,
                email="other@example.com",
                full_name="Other",
                password_hash=hash_password("password123"),
                role="supervisor",
                status="active",
            )
        )
        from api.models.exam import Exam
        from api.models.exam_session import ExamSession
        from api.models.participant import Participant

        exam = Exam(
            title="Other Exam",
            duration_minutes=30,
            status="published",
            created_by=other_supervisor,
        )
        self.session.add(exam)
        self.session.flush()
        now = datetime.now(timezone.utc)
        es = ExamSession(
            exam_id=exam.id,
            scheduled_start=now,
            scheduled_end=now + timedelta(hours=1),
            status="running",
        )
        self.session.add(es)
        self.session.flush()
        p = Participant(
            exam_session_id=es.id,
            student_id=self.student_id,
            join_status="joined",
        )
        self.session.add(p)
        self.session.commit()
        # Start as student through that session is not possible via
        # our app exam_session easily; instead create monitoring
        # session directly.
        from api.services.monitoring_session_service import (
            MonitoringSessionService,
        )

        ms, _ = MonitoringSessionService().get_or_create(
            self.session, participant_id=p.id
        )
        self.session.commit()
        ms_id = ms.id
        self.session.close()
        self._register_worker(ms_id)
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/stop",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_admin_any(self):
        ms_id = self._start_session(self.student_token)
        self._register_worker(ms_id)
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/stop",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 200)

    def test_unauthenticated(self):
        ms_id = self._start_session(self.student_token)
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/stop",
        )
        self.assertIn(response.status_code, (401, 403))

    # Lifecycle

    def test_normal_stop(self):
        ms_id = self._start_session(self.student_token)
        worker = self._register_worker(ms_id)
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/stop",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["result"], "stopped")
        self.assertTrue(worker.stopped)
        # DB state
        session = self.Session()
        from api.models.monitoring_session import MonitoringSession

        ms = session.get(MonitoringSession, ms_id)
        self.assertEqual(ms.status, "disconnected")
        session.close()

    def test_repeated_stop(self):
        ms_id = self._start_session(self.student_token)
        self._register_worker(ms_id)
        first = asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/stop",
            headers=self.auth(self.student_token),
        )
        second = asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/stop",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(first.json()["result"], "stopped")
        self.assertEqual(second.json()["result"], "already_stopped")

    def test_concurrent_stop(self):
        ms_id = self._start_session(self.student_token)
        self._register_worker(ms_id)
        results = []

        def call():
            results.append(
                asgi_request(
                    self.app,
                    "POST",
                    f"/api/v1/monitoring-sessions/{ms_id}/stop",
                    headers=self.auth(self.student_token),
                )
            )

        threads = [threading.Thread(target=call) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5)
        self.assertEqual(len(results), 2)
        for r in results:
            self.assertIn(r.status_code, (200,))
            self.assertIn(
                r.json()["result"], ("stopped", "already_stopped")
            )

    def test_stop_during_startup(self):
        # Make factory block so worker stays starting.
        release = threading.Event()

        def blocking_factory(monitoring_session_id):
            release.wait(timeout=5)
            return FakeWorker()

        self.app.state.worker_factory = blocking_factory
        # Create monitoring session row directly as pending.
        session = self.Session()
        from api.models.monitoring_session import MonitoringSession

        ms = None
        # Use existing participant.
        from api.services.monitoring_session_service import (
            MonitoringSessionService,
        )

        ms, _ = MonitoringSessionService().get_or_create(
            session, participant_id=self.participant.id
        )
        session.commit()
        ms_id = ms.id
        session.close()

        # Reserve as starting.
        self.app.state.worker_registry.reserve(ms_id)

        def worker_thread():
            try:
                self.app.state.worker_registry.start_worker(
                    ms_id, lambda mid: blocking_factory(mid)
                )
            except Exception:
                pass

        t = threading.Thread(target=worker_thread)
        t.start()
        time.sleep(0.2)
        release.set()
        t.join(timeout=5)

        # Now stop.
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/stop",
            headers=self.auth(self.student_token),
        )
        self.assertIn(response.status_code, (200,))

    def test_stop_during_shutdown(self):
        ms_id = self._start_session(self.student_token)
        self._register_worker(ms_id)
        self.app.state.worker_registry.begin_shutdown()
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/stop",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 200)

    def test_already_stopped(self):
        ms_id = self._start_session(self.student_token)
        worker = self._register_worker(ms_id)
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/stop",
            headers=self.auth(self.student_token),
        )
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/stop",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.json()["result"], "already_stopped")

    def test_already_ended_with_worker(self):
        self.app.state.worker_factory = lambda mid: FakeWorker()
        ms_id = self._start_session(self.student_token)
        worker = self._register_worker(ms_id)
        # Mark ended in DB.
        session = self.Session()
        from api.models.monitoring_session import MonitoringSession

        ms = session.get(MonitoringSession, ms_id)
        ms.status = "ended"
        session.commit()
        session.close()
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/stop",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.json()["result"], "already_ended")
        self.assertTrue(worker.stopped)

    def test_failed_worker(self):
        worker = FakeWorker(should_stop=False)
        self.app.state.worker_factory = lambda mid: worker
        ms_id = self._start_session(self.student_token)
        worker = self._register_worker(ms_id, worker)
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/stop",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.json()["result"], "timeout")

    def test_missing_registry_entry(self):
        ms_id = self._start_session(self.student_token)
        reg = self.app.state.worker_registry
        reg._workers.pop(ms_id, None)
        reg._entries.pop(ms_id, None)
        # Do not register a worker.
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/stop",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.json()["result"], "worker_not_found")
        session = self.Session()
        from api.models.monitoring_session import MonitoringSession

        ms = session.get(MonitoringSession, ms_id)
        self.assertEqual(ms.status, "disconnected")
        session.close()

    def test_dead_worker_thread(self):
        worker = FakeWorker(should_stop=True, thread_alive=True)
        self.app.state.worker_factory = lambda mid: worker
        ms_id = self._start_session(self.student_token)
        worker = self._register_worker(ms_id, worker)
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/stop",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.json()["result"], "timeout")

    def test_confirmed_termination(self):
        self.app.state.worker_factory = lambda mid: FakeWorker(
            should_stop=True, thread_alive=False
        )
        ms_id = self._start_session(self.student_token)
        worker = self._register_worker(ms_id)
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/stop",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.json()["result"], "stopped")
        self.assertTrue(worker.stopped)

    # Database

    def test_active_to_disconnected(self):
        ms_id = self._start_session(self.student_token)
        self._register_worker(ms_id)
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/stop",
            headers=self.auth(self.student_token),
        )
        session = self.Session()
        from api.models.monitoring_session import MonitoringSession

        ms = session.get(MonitoringSession, ms_id)
        self.assertEqual(ms.status, "disconnected")
        session.close()

    def test_timeout_preserves_state(self):
        ms_id = self._start_session(self.student_token)
        worker = FakeWorker(should_stop=False)
        self._register_worker(ms_id, worker)
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/stop",
            headers=self.auth(self.student_token),
        )
        session = self.Session()
        from api.models.monitoring_session import MonitoringSession

        ms = session.get(MonitoringSession, ms_id)
        self.assertEqual(ms.status, "connecting")
        session.close()

    def test_db_update_exception(self):
        ms_id = self._start_session(self.student_token)
        self._register_worker(ms_id)
        import api.routers.monitoring_sessions as mod

        original = mod.update_monitoring_session_status
        mod.update_monitoring_session_status = lambda *a, **k: (_ for _ in ()).throw(
            RuntimeError("db down")
        )
        try:
            response = asgi_request(
                self.app,
                "POST",
                f"/api/v1/monitoring-sessions/{ms_id}/stop",
                headers=self.auth(self.student_token),
            )
        finally:
            mod.update_monitoring_session_status = original
        self.assertEqual(response.json()["result"], "failed")

    def test_db_commit_failure(self):
        # Create a monitoring session with no worker identity so the
        # fallback update_status path is used.
        session = self.Session()
        from api.services.monitoring_session_service import (
            MonitoringSessionService,
        )
        from api.models.monitoring_session import MonitoringSession

        ms, _ = MonitoringSessionService().get_or_create(
            session, participant_id=self.participant.id
        )
        ms.status = "connecting"
        ms.worker_instance_id = None
        session.commit()
        ms_id = ms.id
        session.close()

        # Monkeypatch update_status to raise.
        import api.services.monitoring_session_service as svc

        original = svc.MonitoringSessionService.update_status

        def failing_update(self, session, monitoring_session, status):
            raise RuntimeError("commit failed")

        svc.MonitoringSessionService.update_status = failing_update
        try:
            response = asgi_request(
                self.app,
                "POST",
                f"/api/v1/monitoring-sessions/{ms_id}/stop",
                headers=self.auth(self.student_token),
            )
        finally:
            svc.MonitoringSessionService.update_status = original
        self.assertEqual(response.json()["result"], "failed")

    def test_ended_terminal(self):
        ms_id = self._start_session(self.student_token)
        session = self.Session()
        from api.models.monitoring_session import MonitoringSession

        ms = session.get(MonitoringSession, ms_id)
        ms.status = "ended"
        session.commit()
        session.close()
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/stop",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.json()["result"], "already_ended")
        session = self.Session()
        ms = session.get(MonitoringSession, ms_id)
        self.assertEqual(ms.status, "ended")
        session.close()

    def test_failed_to_ended_service(self):
        session = self.Session()
        from api.services.monitoring_session_service import (
            MonitoringSessionService,
        )
        from api.models.monitoring_session import MonitoringSession

        ms, _ = MonitoringSessionService().get_or_create(
            session, participant_id=self.participant.id
        )
        ms.status = "failed"
        session.commit()
        MonitoringSessionService().update_status(
            session, ms, status="ended"
        )
        session.commit()
        self.assertEqual(ms.status, "ended")
        session.close()

    def test_stale_worker_identity(self):
        session = self.Session()
        from api.services.monitoring_session_service import (
            MonitoringSessionService,
        )
        from api.models.monitoring_session import MonitoringSession

        ms, _ = MonitoringSessionService().get_or_create(
            session, participant_id=self.participant.id
        )
        worker_id = str(uuid.uuid4())
        MonitoringSessionService().bind_worker(
            session, ms, worker_instance_id=worker_id
        )
        session.commit()
        gen = ms.worker_generation
        # Bind a newer worker.
        new_worker_id = str(uuid.uuid4())
        ms.status = "pending"
        session.commit()
        # Reset to pending to allow rebind.
        ms.status = "pending"
        session.commit()
        MonitoringSessionService().bind_worker(
            session, ms, worker_instance_id=new_worker_id
        )
        session.commit()
        session.close()

        # Old worker tries to update.
        result = update_monitoring_session_status(
            self.Session,
            monitoring_session_id=ms.id,
            worker_instance_id=worker_id,
            worker_generation=gen,
            expected_statuses=("connecting",),
            new_status="disconnected",
        )
        self.assertNotEqual(str(result), "success")

    def test_missing_entry_preserves_identity(self):
        ms_id = self._start_session(self.student_token)
        session = self.Session()
        from api.models.monitoring_session import MonitoringSession

        ms = session.get(MonitoringSession, ms_id)
        before_id = ms.worker_instance_id
        before_gen = ms.worker_generation
        session.close()
        # No worker registered; call stop.
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/stop",
            headers=self.auth(self.student_token),
        )
        session = self.Session()
        ms = session.get(MonitoringSession, ms_id)
        self.assertEqual(ms.worker_instance_id, before_id)
        self.assertEqual(ms.worker_generation, before_gen)
        session.close()


if __name__ == "__main__":
    unittest.main()
