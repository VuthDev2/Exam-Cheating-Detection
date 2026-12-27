"""API-level monitoring-session worker lifecycle tests."""

import asyncio
import threading
import time
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, event as sa_event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.dependencies as dependencies
import api.main as api_main
from api.config import Settings
from api.main import create_app
from api.models import Base, User
from api.models.exam import Exam
from api.models.exam_session import ExamSession
from api.models.exam_session_supervisor import ExamSessionSupervisor
from api.models.monitoring_event import MonitoringEvent
from api.models.monitoring_session import MonitoringSession
from api.models.participant import Participant
from api.security import create_access_token, hash_password
from monitoring.session_event_worker import (
    SqlAlchemyPersistenceAdapter,
)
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
    def __init__(self, *, should_stop=True):
        self.started = False
        self.stopped = False
        self.should_stop = should_stop

    def start(self):
        self.started = True

    def stop(self, timeout=None):
        if not self.should_stop:
            return {
                "delivery_thread_alive": True,
                "shutdown_complete": False,
                "ok": False,
            }
        self.stopped = True
        return {
            "delivery_thread_alive": False,
            "shutdown_complete": True,
            "ok": True,
        }


class MonitoringSessionApiLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False
        )
        self.session = self.Session()

        self.admin_id = str(uuid.uuid4())
        self.supervisor_id = str(uuid.uuid4())
        self.student_id = str(uuid.uuid4())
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
                app_name="Lifecycle API Test",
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

        exam_response = asgi_request(
            self.app,
            "POST",
            "/api/v1/exams",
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
            self.app,
            "POST",
            "/api/v1/exam-sessions",
            headers=self.auth(self.admin_token),
            json_body={
                "exam_id": self.exam_id,
                "scheduled_start": (
                    now - timedelta(minutes=5)
                ).isoformat(),
                "scheduled_end": (
                    now + timedelta(hours=1)
                ).isoformat(),
            },
        )
        self.session_id = session_response.json()["id"]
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

        asgi_request(
            self.app, "PATCH",
            f"/api/v1/exam-sessions/{self.session_id}",
            headers=self.auth(self.admin_token),
            json_body={"status": "running"},
        )

        self.worker = FakeWorker()
        self.app.state.worker_factory = lambda mid: self.worker

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        self.engine.dispose()

    def auth(self, token):
        return {"Authorization": "Bearer " + token}

    def assign(self):
        return asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/participants",
            headers=self.auth(self.admin_token),
            json_body={"student_id": self.student_id},
        )

    def join(self):
        return asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/join",
            headers=self.auth(self.student_token),
        )

    def start_path(self):
        return (
            f"/api/v1/exam-sessions/{self.session_id}"
            f"/monitoring-session"
        )

    def test_commit_failure_prevents_worker_and_rolls_back(self):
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
                self.app,
                "POST",
                self.start_path(),
                headers=self.auth(self.student_token),
            )
        finally:
            OrmSession.commit = original_commit

        self.assertEqual(response.status_code, 500)
        self.assertEqual(calls, [])

        self.assertEqual(
            self.app.state.worker_registry.snapshot()["worker_count"], 0
        )

    def test_supervisor_cannot_start_monitoring_session(self):
        self.assign()
        self.join()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )
        response = asgi_request(
            self.app,
            "POST",
            self.start_path(),
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_administrator_cannot_start_monitoring_session(self):
        admin_id = str(uuid.uuid4())
        session = self.Session()
        session.add(
            User(
                id=admin_id,
                email="admin2@example.com",
                full_name="Admin",
                password_hash=hash_password("password123"),
                role="administrator",
                status="active",
            )
        )
        session.commit()
        session.close()
        admin_token = create_access_token(
            subject=admin_id, secret=SECRET
        )
        self.assign()
        self.join()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )
        response = asgi_request(
            self.app,
            "POST",
            self.start_path(),
            headers=self.auth(admin_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_eligible_student_can_start_monitoring_session(self):
        self.assign()
        self.join()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )
        response = asgi_request(
            self.app,
            "POST",
            self.start_path(),
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.status_code, 201)

    def test_concurrent_api_starts_serialize_without_duplicate_worker(self):
        self.assign()
        self.join()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )

        started = threading.Event()
        release = threading.Event()
        calls = []

        def blocking_factory(monitoring_session_id):
            calls.append(monitoring_session_id)
            started.set()
            release.wait(timeout=5)
            return self.worker

        self.app.state.worker_factory = blocking_factory

        owner_result = {}
        waiter_result = {}

        def owner():
            owner_result["response"] = asgi_request(
                self.app,
                "POST",
                self.start_path(),
                headers=self.auth(self.student_token),
            )

        def waiter():
            waiter_result["response"] = asgi_request(
                self.app,
                "POST",
                self.start_path(),
                headers=self.auth(self.student_token),
            )

        owner_thread = threading.Thread(target=owner)
        owner_thread.start()
        self.assertTrue(started.wait(timeout=5))

        # The route serializes duplicate starts per session/student, so the
        # second request waits for the first instead of racing worker startup.
        waiter_thread = threading.Thread(target=waiter)
        waiter_thread.start()
        time.sleep(0.3)
        self.assertEqual(waiter_result, {})

        release.set()
        owner_thread.join(timeout=5)
        waiter_thread.join(timeout=5)
        self.assertEqual(owner_result["response"].status_code, 201)
        self.assertEqual(
            waiter_result["response"].status_code,
            200,
            waiter_result["response"].body,
        )
        self.assertEqual(len(calls), 1)
        self.assertEqual(
            owner_result["response"].json()["monitoring_session"]["id"],
            waiter_result["response"].json()["monitoring_session"]["id"],
        )

        retry = asgi_request(
            self.app,
            "POST",
            self.start_path(),
            headers=self.auth(self.student_token),
        )
        self.assertEqual(retry.status_code, 200)

    def test_lifespan_shutdown_failure_surfaces(self):
        app = create_app(
            Settings(
                app_name="Shutdown Race Test",
                api_prefix="/api/v1",
                jwt_secret=SECRET,
            )
        )
        registry = app.state.worker_registry
        worker = FakeWorker(should_stop=False)
        registry.register("session-1", worker)

        calls = []

        original_shutdown = api_main.shutdown_database

        def tracked_shutdown():
            calls.append("shutdown_database")
            return original_shutdown()

        api_main.shutdown_database = tracked_shutdown
        try:
            async def run():
                async with app.router.lifespan_context(app):
                    pass

            with self.assertRaises(RuntimeError):
                asyncio.run(run())
        finally:
            api_main.shutdown_database = original_shutdown

        self.assertNotIn("shutdown_database", calls)

    def test_worker_persistence_uses_independent_session(self):
        session = self.Session()
        now = datetime.now(timezone.utc)
        student_id = str(uuid.uuid4())
        supervisor_id = str(uuid.uuid4())
        session.add_all(
            [
                User(
                    id=student_id,
                    email=f"{student_id}@example.com",
                    full_name="Student",
                    password_hash="hash",
                    role="student",
                    status="active",
                ),
                User(
                    id=supervisor_id,
                    email=f"{supervisor_id}@example.com",
                    full_name="Supervisor",
                    password_hash="hash",
                    role="supervisor",
                    status="active",
                ),
            ]
        )
        session.flush()

        exam = Exam(
            title="Exam",
            duration_minutes=60,
            status="published",
            created_by=supervisor_id,
        )
        session.add(exam)
        session.flush()

        exam_session = ExamSession(
            exam_id=exam.id,
            scheduled_start=now - timedelta(minutes=5),
            scheduled_end=now + timedelta(hours=1),
            status="running",
        )
        session.add(exam_session)
        session.flush()

        participant = Participant(
            exam_session_id=exam_session.id,
            student_id=student_id,
            join_status="joined",
            joined_at=now,
        )
        session.add(participant)
        session.flush()

        from api.services.monitoring_session_service import (
            MonitoringSessionService,
        )

        monitoring_session = (
            MonitoringSessionService().create(
                session, participant_id=participant.id
            )
        )
        session.commit()
        monitoring_session_id = monitoring_session.id
        session.close()

        request_session = self.Session()
        try:
            request_session.rollback()
        finally:
            request_session.close()

        class FakeRecord:
            def __init__(self, data):
                self.data = data

            def to_dict(self):
                return self.data

        adapter = SqlAlchemyPersistenceAdapter(self.Session)
        event_ids = adapter.persist(
            monitoring_session_id,
            [
                FakeRecord(
                    {
                        "event_type": "NO_FACE_DETECTED",
                        "description": "No face.",
                        "occurred_at": now,
                    }
                )
            ],
        )
        self.assertEqual(len(event_ids), 1)

        verify = self.Session()
        try:
            count = verify.query(MonitoringEvent).filter_by(
                monitoring_session_id=monitoring_session_id
            ).count()
            self.assertEqual(count, 1)
        finally:
            verify.close()


if __name__ == "__main__":
    unittest.main()