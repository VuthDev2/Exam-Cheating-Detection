"""Stage 8.4-K1: student monitoring-session API tests."""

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
from api.models.exam_session_supervisor import ExamSessionSupervisor
from api.models.user import User as UserModel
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


class MonitoringSessionApiTests(unittest.TestCase):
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
                app_name="Monitoring API Test",
                api_prefix="/api/v1",
                jwt_secret=SECRET,
            )
        )

        class FakeWorker:
            state = None

            def start(self):
                return None

            def stop(self, timeout=None):
                return {
                    "delivery_thread_alive": False,
                    "shutdown_complete": True,
                    "ok": True,
                }

        self.fake_worker = FakeWorker()

        def fake_factory(monitoring_session_id):
            return self.fake_worker

        self.app.state.worker_factory = fake_factory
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

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        self.engine.dispose()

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

    def test_unauthenticated(self):
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
        )
        self.assertEqual(response.status_code, 401)

    def test_role_restriction(self):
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

    def test_unassigned(self):
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_unjoined(self):
        self.assign()
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 409)

    def test_inactive_student(self):
        self.assign()
        self.join()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )
        # disable student in database
        session = self.Session()
        user = session.get(UserModel, self.student_id)
        user.status = "disabled"
        session.commit()
        session.close()
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 401)

    def test_cancelled_session(self):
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

    def test_finished_session(self):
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
            json_body={"status": "running"},
        )
        asgi_request(
            self.app, "PATCH",
            f"/api/v1/exam-sessions/{self.session_id}",
            headers=self.auth(self.admin_token),
            json_body={"status": "finished"},
        )
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 409)

    def test_start_success_and_repeat(self):
        self.assign()
        self.join()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )
        # Real worker startup is not allowed in these tests, so use a
        # controlled fake factory.
        worker = type("FakeWorker", (), {"state": None})()
        worker.started = False

        def fake_factory(monitoring_session_id):
            worker.started = True
            return worker

        self.app.state.worker_factory = fake_factory

        first = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(first.status_code, 201)
        second = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(second.status_code, 200)
        self.assertEqual(
            first.json()["monitoring_session"]["id"],
            second.json()["monitoring_session"]["id"],
        )

    def test_list_isolation(self):
        self.assign()
        self.join()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        # student2 has no session
        response = asgi_request(
            self.app, "GET", "/api/v1/me/monitoring-sessions",
            headers=self.auth(self.student2_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 0)
        response = asgi_request(
            self.app, "GET", "/api/v1/me/monitoring-sessions",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)

    def test_detail_cross_student(self):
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
        ms_id = response.json()["monitoring_session"]["id"]
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}",
            headers=self.auth(self.student2_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_detail_not_found(self):
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{uuid.uuid4()}",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 404)

    def test_error_envelope(self):
        self.assign()
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 409)
        self.assertIn("error", response.json())


    def _create_monitoring_session(self):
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
        return response.json()["monitoring_session"]["id"]

    def test_supervisor_list_access(self):
        ms_id = self._create_monitoring_session()
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-sessions",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)
        item = response.json()["items"][0]
        self.assertEqual(item["id"], ms_id)
        self.assertIn("worker_available", item)
        self.assertIn("worker_state", item)

    def test_admin_list_access(self):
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
        self._create_monitoring_session()
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-sessions",
            headers=self.auth(admin_token),
        )
        self.assertEqual(response.status_code, 200)

    def test_student_list_denied(self):
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-sessions",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_detail_student_own(self):
        ms_id = self._create_monitoring_session()
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["id"], ms_id)

    def test_detail_student_cross_denied(self):
        ms_id = self._create_monitoring_session()
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}",
            headers=self.auth(self.student2_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_detail_supervisor_managed(self):
        ms_id = self._create_monitoring_session()
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 200)

    def test_worker_availability_missing(self):
        ms_id = self._create_monitoring_session()
        registry = self.app.state.worker_registry
        with registry._lock:
            registry._workers.pop(ms_id, None)
            registry._entries.pop(ms_id, None)
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["worker_available"])
        self.assertEqual(response.json()["worker_state"], "unavailable")

    def test_worker_availability_running(self):
        ms_id = self._create_monitoring_session()
        registry = self.app.state.worker_registry
        with registry._lock:
            registry._workers.pop(ms_id, None)
            registry._entries.pop(ms_id, None)
        worker = type(
            "FakeWorker", (), {"state": None, "_delivery_thread": None}
        )()

        class _LiveThread:
            def is_alive(self):
                return True

        worker._delivery_thread = _LiveThread()
        registry.register(ms_id, worker)
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["worker_available"])
        self.assertEqual(response.json()["worker_state"], "running")

    def test_worker_availability_failed(self):
        ms_id = self._create_monitoring_session()
        registry = self.app.state.worker_registry
        registry.reserve(ms_id)
        registry.fail_reservation(ms_id)
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["worker_available"])
        self.assertEqual(response.json()["worker_state"], "unavailable")

    def test_worker_availability_stopped(self):
        ms_id = self._create_monitoring_session()
        registry = self.app.state.worker_registry
        worker = type("FakeWorker", (), {})()

        def stop(timeout=None):
            return {
                "delivery_thread_alive": False,
                "shutdown_complete": True,
                "ok": True,
            }

        worker.stop = stop
        registry.register(ms_id, worker)
        registry.stop(ms_id)
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["worker_available"])
        self.assertEqual(response.json()["worker_state"], "unavailable")

    def test_calibration_status_independent(self):
        ms_id = self._create_monitoring_session()
        registry = self.app.state.worker_registry
        with registry._lock:
            registry._workers.pop(ms_id, None)
            registry._entries.pop(ms_id, None)
        session = self.Session()
        from api.models.monitoring_session import MonitoringSession

        ms = session.get(MonitoringSession, ms_id)
        ms.calibration_status = "calibrated"
        session.commit()
        session.close()
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["calibration_status"], "calibrated"
        )
        self.assertFalse(response.json()["worker_available"])

    def test_pagination_stable(self):
        self._create_monitoring_session()
        # create second student session
        student3_id = str(uuid.uuid4())
        session = self.Session()
        session.add(
            User(
                id=student3_id,
                email="student3@example.com",
                full_name="Student Three",
                password_hash=hash_password("password123"),
                role="student",
                status="active",
            )
        )
        session.commit()
        session.close()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/participants",
            headers=self.auth(self.admin_token),
            json_body={"student_id": student3_id},
        )
        # join as student3
        token3 = create_access_token(
            subject=student3_id, secret=SECRET
        )
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/join",
            headers=self.auth(token3),
        )
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(token3),
            json_body={"notice_version": "1"},
        )
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(token3),
        )
        first_page = asgi_request(
            self.app, "GET",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-sessions?limit=1&offset=0",
            headers=self.auth(self.supervisor_token),
        )
        second_page = asgi_request(
            self.app, "GET",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-sessions?limit=1&offset=1",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(first_page.status_code, 200)
        self.assertEqual(second_page.status_code, 200)
        self.assertEqual(first_page.json()["total"], 2)
        first_id = first_page.json()["items"][0]["id"]
        second_id = second_page.json()["items"][0]["id"]
        self.assertNotEqual(first_id, second_id)


    def _add_events(self, ms_id, records):
        from api.services.monitoring_event_service import (
            MonitoringEventService,
        )

        session = self.Session()
        MonitoringEventService().create_events(
            session, ms_id, records
        )
        session.commit()
        session.close()

    def test_events_admin_read(self):
        admin_id = str(uuid.uuid4())
        session = self.Session()
        session.add(
            User(
                id=admin_id,
                email="admin2@example.com",
                full_name="Admin2",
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
        ms_id = self._create_monitoring_session()
        self._add_events(
            ms_id,
            [
                {
                    "event_type": "NO_FACE_DETECTED",
                    "description": "No face.",
                    "occurred_at": datetime.now(timezone.utc),
                }
            ],
        )
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/events",
            headers=self.auth(admin_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)
        item = response.json()["items"][0]
        self.assertEqual(item["event_type"], "NO_FACE_DETECTED")
        self.assertIn("occurred_at", item)
        self.assertNotIn("worker", item)

    def test_events_supervisor_read(self):
        ms_id = self._create_monitoring_session()
        self._add_events(
            ms_id,
            [
                {
                    "event_type": "MULTIPLE_FACES",
                    "description": "Multiple.",
                    "face_count": 2,
                    "occurred_at": datetime.now(timezone.utc),
                }
            ],
        )
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/events",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)

    def test_events_student_denied(self):
        ms_id = self._create_monitoring_session()
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/events",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_events_missing_session(self):
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{uuid.uuid4()}/events",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 404)

    def test_events_default_pagination(self):
        ms_id = self._create_monitoring_session()
        records = []
        base = datetime.now(timezone.utc)
        for i in range(3):
            records.append(
                {
                    "event_type": "NO_FACE_DETECTED",
                    "description": f"e{i}",
                    "occurred_at": base,
                }
            )
        self._add_events(ms_id, records)
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/events",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["limit"], 50)
        self.assertEqual(response.json()["offset"], 0)
        self.assertEqual(response.json()["total"], 3)
        self.assertEqual(len(response.json()["items"]), 3)

    def test_events_custom_pagination(self):
        ms_id = self._create_monitoring_session()
        records = []
        base = datetime.now(timezone.utc)
        for i in range(3):
            records.append(
                {
                    "event_type": "NO_FACE_DETECTED",
                    "description": f"e{i}",
                    "occurred_at": base,
                }
            )
        self._add_events(ms_id, records)
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/events?limit=2&offset=1",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["items"]), 2)
        self.assertEqual(response.json()["total"], 3)

    def test_events_negative_offset_rejected(self):
        ms_id = self._create_monitoring_session()
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/events?offset=-1",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 422)

    def test_events_invalid_limit_rejected(self):
        ms_id = self._create_monitoring_session()
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/events?limit=0",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 422)

    def test_events_exact_filter(self):
        ms_id = self._create_monitoring_session()
        base = datetime.now(timezone.utc)
        self._add_events(
            ms_id,
            [
                {
                    "event_type": "NO_FACE_DETECTED",
                    "description": "a",
                    "occurred_at": base,
                },
                {
                    "event_type": "MULTIPLE_FACES",
                    "description": "b",
                    "face_count": 2,
                    "occurred_at": base,
                },
            ],
        )
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/events?event_type=MULTIPLE_FACES",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)
        self.assertEqual(
            response.json()["items"][0]["event_type"],
            "MULTIPLE_FACES",
        )

    def test_events_review_status_and_priority(self):
        from api.services.monitoring_event_service import (
            MonitoringEventService,
        )

        ms_id = self._create_monitoring_session()
        base = datetime.now(timezone.utc)
        session = self.Session()
        events = MonitoringEventService().create_events(
            session,
            ms_id,
            [
                {
                    "event_type": "NO_FACE_DETECTED",
                    "description": "first",
                    "occurred_at": base,
                },
                {
                    "event_type": "MULTIPLE_FACES",
                    "description": "second",
                    "face_count": 2,
                    "occurred_at": base + timedelta(seconds=1),
                },
            ],
        )
        session.commit()
        session.close()

        review_response = asgi_request(
            self.app, "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/reviews",
            headers=self.auth(self.supervisor_token),
            json_body={
                "decision": "no_issue",
                "monitoring_event_id": events[0].id,
                "notes": None,
            },
        )
        self.assertIn(review_response.status_code, (200, 201))

        default_response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/events",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(default_response.status_code, 200)
        self.assertEqual(
            [item["id"] for item in default_response.json()["items"]],
            [events[0].id, events[1].id],
        )

        priority_response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/events?prioritize_unreviewed=true",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(priority_response.status_code, 200)
        self.assertEqual(
            [item["id"] for item in priority_response.json()["items"]],
            [events[1].id, events[0].id],
        )

        unreviewed_response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/events?review_status=unreviewed",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(unreviewed_response.status_code, 200)
        self.assertEqual(unreviewed_response.json()["total"], 1)
        self.assertEqual(
            unreviewed_response.json()["items"][0]["id"],
            events[1].id,
        )

        reviewed_response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/events?review_status=reviewed",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(reviewed_response.status_code, 200)
        self.assertEqual(reviewed_response.json()["total"], 1)
        self.assertEqual(
            reviewed_response.json()["items"][0]["id"],
            events[0].id,
        )

        invalid_response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/events?review_status=bogus",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(invalid_response.status_code, 422)

    def test_events_unknown_type_rejected(self):
        ms_id = self._create_monitoring_session()
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/events?event_type=BOGUS",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 422)

    def test_events_total_reflects_filter(self):
        ms_id = self._create_monitoring_session()
        base = datetime.now(timezone.utc)
        self._add_events(
            ms_id,
            [
                {
                    "event_type": "NO_FACE_DETECTED",
                    "description": "a",
                    "occurred_at": base,
                },
                {
                    "event_type": "NO_FACE_DETECTED",
                    "description": "b",
                    "occurred_at": base,
                },
                {
                    "event_type": "MULTIPLE_FACES",
                    "description": "c",
                    "occurred_at": base,
                },
            ],
        )
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/events?event_type=NO_FACE_DETECTED",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 2)

    def test_events_deterministic_ordering(self):
        ms_id = self._create_monitoring_session()
        base = datetime.now(timezone.utc)
        self._add_events(
            ms_id,
            [
                {
                    "event_type": "NO_FACE_DETECTED",
                    "description": "second",
                    "occurred_at": base,
                },
                {
                    "event_type": "MULTIPLE_FACES",
                    "description": "first",
                    "occurred_at": base,
                },
            ],
        )
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/events",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 200)
        items = response.json()["items"]
        # With equal timestamps, id ascending is the tie-breaker.
        ids = [item["id"] for item in items]
        self.assertEqual(ids, sorted(ids))

    def test_events_empty_result(self):
        ms_id = self._create_monitoring_session()
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/events",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 0)
        self.assertEqual(response.json()["items"], [])

    def test_events_response_fields_only_approved(self):
        ms_id = self._create_monitoring_session()
        base = datetime.now(timezone.utc)
        self._add_events(
            ms_id,
            [
                {
                    "event_type": "HEAD_ORIENTATION_CHANGE",
                    "description": "Head turned.",
                    "confidence": 0.5,
                    "face_count": 1,
                    "occurred_at": base,
                }
            ],
        )
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/events",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 200)
        item = response.json()["items"][0]
        expected = {
            "id",
            "event_type",
            "description",
            "confidence",
            "face_count",
            "occurred_at",
        }
        self.assertEqual(set(item.keys()), expected)


    def test_review_create_and_list_supervisor(self):
        ms_id = self._create_monitoring_session()
        create = asgi_request(
            self.app, "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/reviews",
            headers=self.auth(self.supervisor_token),
            json_body={
                "decision": "needs_attention",
                "notes": "Check this.",
            },
        )
        self.assertEqual(create.status_code, 201)
        self.assertEqual(
            create.json()["decision"], "needs_attention"
        )
        self.assertEqual(
            create.json()["reviewer_id"], self.supervisor_id
        )
        listing = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/reviews",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.json()["total"], 1)

    def test_review_admin_retrieve(self):
        admin_id = str(uuid.uuid4())
        session = self.Session()
        session.add(
            User(
                id=admin_id,
                email="admin3@example.com",
                full_name="Admin3",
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
        ms_id = self._create_monitoring_session()
        asgi_request(
            self.app, "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/reviews",
            headers=self.auth(self.supervisor_token),
            json_body={"decision": "no_issue"},
        )
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/reviews",
            headers=self.auth(admin_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)

    def test_review_student_denied(self):
        ms_id = self._create_monitoring_session()
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/reviews",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 403)
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/reviews",
            headers=self.auth(self.student_token),
            json_body={"decision": "no_issue"},
        )
        self.assertEqual(response.status_code, 403)

    def test_review_missing_session(self):
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{uuid.uuid4()}/reviews",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 404)
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/monitoring-sessions/{uuid.uuid4()}/reviews",
            headers=self.auth(self.supervisor_token),
            json_body={"decision": "no_issue"},
        )
        self.assertEqual(response.status_code, 404)

    def test_review_invalid_decision(self):
        ms_id = self._create_monitoring_session()
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/reviews",
            headers=self.auth(self.supervisor_token),
            json_body={"decision": "confirmed_misconduct"},
        )
        self.assertEqual(response.status_code, 422)

    def test_review_reviewer_identity_from_auth(self):
        ms_id = self._create_monitoring_session()
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/reviews",
            headers=self.auth(self.supervisor_token),
            json_body={
                "decision": "no_issue",
                "reviewer_id": self.student_id,
            },
        )
        # extra field is forbidden
        self.assertEqual(response.status_code, 422)

    def test_review_event_reference_must_belong(self):
        ms_id = self._create_monitoring_session()
        # Create a second monitoring session for student2.
        self.assign(student_id=self.student2_id)
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/join",
            headers=self.auth(self.student2_token),
        )
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student2_token),
            json_body={"notice_version": "1"},
        )
        second = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student2_token),
        )
        self.assertEqual(second.status_code, 201)
        other_ms = second.json()["monitoring_session"]["id"]
        base = datetime.now(timezone.utc)
        self._add_events(
            other_ms,
            [
                {
                    "event_type": "NO_FACE_DETECTED",
                    "description": "x",
                    "occurred_at": base,
                }
            ],
        )
        # get event id
        session = self.Session()
        from api.models.monitoring_event import MonitoringEvent

        event = session.query(MonitoringEvent).filter(
            MonitoringEvent.monitoring_session_id == other_ms
        ).first()
        event_id = event.id
        session.close()
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/reviews",
            headers=self.auth(self.supervisor_token),
            json_body={
                "decision": "no_issue",
                "monitoring_event_id": event_id,
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_review_event_reference_valid(self):
        ms_id = self._create_monitoring_session()
        base = datetime.now(timezone.utc)
        self._add_events(
            ms_id,
            [
                {
                    "event_type": "NO_FACE_DETECTED",
                    "description": "x",
                    "occurred_at": base,
                }
            ],
        )
        session = self.Session()
        from api.models.monitoring_event import MonitoringEvent

        event = session.query(MonitoringEvent).filter(
            MonitoringEvent.monitoring_session_id == ms_id
        ).first()
        event_id = event.id
        session.close()
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/monitoring-sessions/{ms_id}/reviews",
            headers=self.auth(self.supervisor_token),
            json_body={
                "decision": "no_issue",
                "monitoring_event_id": event_id,
            },
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.json()["monitoring_event_id"], event_id
        )

    def test_review_pagination_and_ordering(self):
        ms_id = self._create_monitoring_session()
        for i in range(3):
            asgi_request(
                self.app, "POST",
                f"/api/v1/monitoring-sessions/{ms_id}/reviews",
                headers=self.auth(self.supervisor_token),
                json_body={"decision": "no_issue"},
            )
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/reviews?limit=2&offset=1",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 3)
        self.assertEqual(len(response.json()["items"]), 2)
        items = response.json()["items"]
        keys = [(item["created_at"], item["id"]) for item in items]
        self.assertEqual(keys, sorted(keys))

    def test_review_empty_list(self):
        ms_id = self._create_monitoring_session()
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/monitoring-sessions/{ms_id}/reviews",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 0)
        self.assertEqual(response.json()["items"], [])

    def test_review_append_only_no_update_delete(self):
        paths = sorted(
            __import__("api.main", fromlist=["app"]).app.openapi()["paths"]
        )
        self.assertNotIn(
            f"/api/v1/monitoring-sessions/{{monitoring_session_id}}/reviews/{{review_id}}",
            paths,
        )


if __name__ == "__main__":
    unittest.main()