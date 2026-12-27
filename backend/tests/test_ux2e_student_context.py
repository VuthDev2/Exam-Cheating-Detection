"""UX-2E: student context API tests (authorization, aggregation, privacy)."""

import unittest
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, event as sa_event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.dependencies as dependencies
from api.config import Settings
from api.main import create_app
from api.models import Base, User
from api.models.exam import Exam
from api.models.exam_session import ExamSession
from api.models.monitoring_session import MonitoringSession
from api.models.participant import Participant
from api.models.exam_session_supervisor import ExamSessionSupervisor
from api.security import create_access_token, hash_password
from tests.api_client import asgi_request

SECRET = "test-jwt-secret-0123456789abcdef0123456789abcdef"

FORBIDDEN_KEYS = {
    "worker_instance_id",
    "worker_generation",
    "connection_id",
    "worker_available",
    "worker_state",
    "events",
    "reviews",
    "confidence",
    "notes",
    "reviewer_id",
    "supervisor_id",
    "supervisor_email",
    "created_by",
    "generation",
    "readiness_internal",
}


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


def collect_keys(value, keys=None):
    if keys is None:
        keys = set()
    if isinstance(value, dict):
        for key, item in value.items():
            keys.add(key)
            collect_keys(item, keys)
    elif isinstance(value, list):
        for item in value:
            collect_keys(item, keys)
    return keys


class FakeWorker:
    def __init__(self):
        self.started = False

    def start(self):
        self.started = True

    def stop(self, timeout=None):
        return {
            "delivery_thread_alive": False,
            "shutdown_complete": True,
            "ok": True,
        }


class StudentContextApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(bind=self.engine, expire_on_commit=False)
        seed = self.Session()

        self.admin_id = str(uuid.uuid4())
        self.supervisor_id = str(uuid.uuid4())
        self.student_id = str(uuid.uuid4())
        self.student2_id = str(uuid.uuid4())
        seed.add_all(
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
                    full_name="Student One",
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
        seed.commit()
        seed.close()

        self._orig_engine = dependencies._engine
        self._orig_factory = dependencies._session_factory
        dependencies._engine = None
        dependencies._session_factory = self.Session

        self.app = create_app(
            Settings(
                app_name="Student Context Test API",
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
            self.app,
            "POST",
            "/api/v1/exams",
            headers=self.auth(self.admin_token),
            json_body={
                "title": "Algorithms Midterm",
                "description": "Bring a pencil.\nNo notes allowed.",
                "duration_minutes": 90,
            },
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
                "scheduled_start": (now - timedelta(minutes=5)).isoformat(),
                "scheduled_end": (now + timedelta(hours=1)).isoformat(),
            },
        )
        self.session_id = session_response.json()["id"]
        asgi_request(
            self.app,
            "PATCH",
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
        self.app.state.worker_factory = lambda mid: self.worker

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        self.engine.dispose()

    def auth(self, token):
        return {"Authorization": "Bearer " + token}

    def assign(self, student_id=None):
        return asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/participants",
            headers=self.auth(self.admin_token),
            json_body={"student_id": student_id or self.student_id},
        )

    def join(self):
        return asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/join",
            headers=self.auth(self.student_token),
        )

    def acknowledge(self):
        return asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )

    def start_monitoring(self):
        return asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-session",
            headers=self.auth(self.student_token),
        )

    def context(self, session_id=None, token=None):
        return asgi_request(
            self.app,
            "GET",
            f"/api/v1/exam-sessions/{session_id or self.session_id}/student-context",
            headers=self.auth(token or self.student_token),
        )

    def set_monitoring_status(self, status):
        db = self.Session()
        try:
            row = db.scalar(
                select(MonitoringSession).join(
                    Participant,
                    MonitoringSession.participant_id == Participant.id,
                ).where(
                    Participant.exam_session_id == self.session_id,
                    Participant.student_id == self.student_id,
                )
            )
            self.assertIsNotNone(row)
            row.status = status
            if status == "ended":
                row.ended_at = datetime.now(timezone.utc)
            db.commit()
            return row.id
        finally:
            db.close()

    def set_join_status(self, join_status):
        db = self.Session()
        try:
            row = db.scalar(
                select(Participant).where(
                    Participant.exam_session_id == self.session_id,
                    Participant.student_id == self.student_id,
                )
            )
            row.join_status = join_status
            if join_status == "submitted":
                row.submitted_at = datetime.now(timezone.utc)
            db.commit()
        finally:
            db.close()

    def test_requires_authentication(self):
        response = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exam-sessions/{self.session_id}/student-context",
        )
        self.assertEqual(response.status_code, 401)

    def test_only_students_allowed(self):
        for token in (self.admin_token, self.supervisor_token):
            response = self.context(token=token)
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.json()["error"]["code"], "forbidden")

    def test_unassigned_student_forbidden(self):
        self.assign()
        response = self.context(token=self.student2_token)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"]["code"], "forbidden")

    def test_missing_session_returns_404(self):
        response = self.context(session_id=str(uuid.uuid4()))
        self.assertEqual(response.status_code, 404)

    def test_draft_exam_rejected(self):
        db = self.Session()
        try:
            draft_exam = Exam(
                title="Draft Exam",
                description="Hidden",
                duration_minutes=30,
                status="draft",
                created_by=self.admin_id,
            )
            db.add(draft_exam)
            db.flush()
            now = datetime.now(timezone.utc)
            draft_session = ExamSession(
                exam_id=draft_exam.id,
                scheduled_start=now,
                scheduled_end=now + timedelta(hours=1),
                status="scheduled",
            )
            db.add(draft_session)
            db.flush()
            db.add(
                Participant(
                    exam_session_id=draft_session.id,
                    student_id=self.student_id,
                )
            )
            db.commit()
            draft_session_id = draft_session.id
        finally:
            db.close()

        response = self.context(session_id=draft_session_id)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.json()["error"]["code"], "exam_not_published"
        )

    def test_aggregates_student_safe_context(self):
        self.assign()
        self.join()
        self.acknowledge()
        response = self.context()
        self.assertEqual(response.status_code, 200)
        body = response.json()

        self.assertEqual(body["session"]["id"], self.session_id)
        self.assertEqual(body["session"]["status"], "running")
        self.assertIsNotNone(body["session"]["scheduled_start"])
        self.assertIsNotNone(body["session"]["started_at"])
        self.assertEqual(body["exam"]["title"], "Algorithms Midterm")
        self.assertEqual(
            body["exam"]["instructions"],
            "Bring a pencil.\nNo notes allowed.",
        )
        self.assertEqual(body["exam"]["duration_minutes"], 90)
        self.assertIsNone(body["exam"]["external_exam_url"])
        self.assertEqual(body["participation"]["join_status"], "joined")
        self.assertIsNotNone(body["participation"]["joined_at"])
        self.assertIsNone(body["participation"]["submitted_at"])
        self.assertEqual(body["monitoring_notice"]["notice_version"], "1")
        self.assertTrue(body["monitoring_notice"]["acknowledged"])
        self.assertIsNone(body["monitoring"]["id"])
        self.assertIsNone(body["monitoring"]["status"])
        self.assertEqual(body["monitoring"]["readiness"], "ready")
        self.assertEqual(body["monitoring"]["blocking_reasons"], [])
        self.assertEqual(
            body["actions"],
            {
                "can_acknowledge_notice": False,
                "can_join": False,
                "can_start_monitoring": True,
                "can_restart_monitoring": False,
                "can_submit": True,
                "can_start_attempt": False,
            },
        )

    def test_scheduled_session_is_not_running(self):
        now = datetime.now(timezone.utc)
        scheduled = asgi_request(
            self.app,
            "POST",
            "/api/v1/exam-sessions",
            headers=self.auth(self.admin_token),
            json_body={
                "exam_id": self.exam_id,
                "scheduled_start": (now + timedelta(hours=1)).isoformat(),
                "scheduled_end": (now + timedelta(hours=2)).isoformat(),
            },
        ).json()
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{scheduled['id']}/participants",
            headers=self.auth(self.admin_token),
            json_body={"student_id": self.student_id},
        )
        response = self.context(session_id=scheduled["id"])
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["session"]["status"], "scheduled")
        self.assertEqual(body["monitoring"]["readiness"], "not_running")
        self.assertIn(
            "session_not_running", body["monitoring"]["blocking_reasons"]
        )
        self.assertIn(
            "notice_not_acknowledged",
            body["monitoring"]["blocking_reasons"],
        )
        self.assertIn("not_joined", body["monitoring"]["blocking_reasons"])
        self.assertEqual(
            body["actions"],
            {
                "can_acknowledge_notice": True,
                "can_join": False,
                "can_start_monitoring": False,
                "can_restart_monitoring": False,
                "can_submit": False,
                "can_start_attempt": False,
            },
        )

    def test_running_invited_student_awaits_notice(self):
        self.assign()
        body = self.context().json()
        self.assertEqual(body["monitoring"]["readiness"], "awaiting_notice")
        self.assertTrue(body["actions"]["can_acknowledge_notice"])
        self.assertTrue(body["actions"]["can_join"])
        self.assertFalse(body["actions"]["can_start_monitoring"])
        self.assertFalse(body["actions"]["can_submit"])

    def test_joined_unacknowledged_student_awaits_notice(self):
        self.assign()
        self.join()
        body = self.context().json()
        self.assertEqual(body["monitoring"]["readiness"], "awaiting_notice")
        self.assertTrue(body["actions"]["can_acknowledge_notice"])
        self.assertFalse(body["actions"]["can_start_monitoring"])
        self.assertTrue(body["actions"]["can_submit"])

    def test_pending_monitoring_is_ready(self):
        self.assign()
        self.join()
        self.acknowledge()
        self.start_monitoring()
        self.set_monitoring_status("pending")
        body = self.context().json()
        self.assertEqual(body["monitoring"]["status"], "pending")
        self.assertEqual(body["monitoring"]["readiness"], "ready")
        self.assertTrue(body["actions"]["can_start_monitoring"])
        self.assertFalse(body["actions"]["can_restart_monitoring"])

    def test_starting_and_active_states(self):
        self.assign()
        self.join()
        self.acknowledge()
        started = self.start_monitoring()
        self.assertIn(started.status_code, (200, 201))

        for status, readiness in (
            ("connecting", "starting"),
            ("calibrating", "starting"),
            ("monitoring", "active"),
        ):
            self.set_monitoring_status(status)
            body = self.context().json()
            self.assertEqual(body["monitoring"]["status"], status)
            self.assertEqual(body["monitoring"]["readiness"], readiness)
            self.assertFalse(body["actions"]["can_start_monitoring"])
            self.assertFalse(body["actions"]["can_restart_monitoring"])
            self.assertTrue(body["actions"]["can_submit"])

    def test_disconnected_and_failed_allow_explicit_retry(self):
        self.assign()
        self.join()
        self.acknowledge()
        self.start_monitoring()
        for status in ("disconnected", "failed"):
            self.set_monitoring_status(status)
            body = self.context().json()
            self.assertEqual(body["monitoring"]["status"], status)
            self.assertEqual(
                body["monitoring"]["readiness"], "needs_attention"
            )
            self.assertFalse(body["actions"]["can_start_monitoring"])
            self.assertTrue(body["actions"]["can_restart_monitoring"])
            self.assertTrue(body["actions"]["can_submit"])

    def test_ended_monitoring_is_completed_and_not_retryable(self):
        self.assign()
        self.join()
        self.acknowledge()
        self.start_monitoring()
        self.set_monitoring_status("ended")
        body = self.context().json()
        self.assertEqual(body["monitoring"]["status"], "ended")
        self.assertEqual(body["monitoring"]["readiness"], "completed")
        self.assertIn("monitoring_ended", body["monitoring"]["blocking_reasons"])
        self.assertFalse(body["actions"]["can_start_monitoring"])
        self.assertFalse(body["actions"]["can_restart_monitoring"])
        self.assertTrue(body["actions"]["can_submit"])

    def test_submitted_participation_is_completed(self):
        self.assign()
        self.join()
        self.acknowledge()
        self.start_monitoring()
        self.set_monitoring_status("ended")
        self.set_join_status("submitted")
        body = self.context().json()
        self.assertEqual(body["participation"]["join_status"], "submitted")
        self.assertEqual(body["monitoring"]["readiness"], "completed")
        self.assertFalse(body["actions"]["can_submit"])
        self.assertFalse(body["actions"]["can_start_monitoring"])
        self.assertFalse(body["actions"]["can_restart_monitoring"])
        self.assertFalse(body["actions"]["can_join"])

    def test_terminal_session_is_completed(self):
        self.assign()
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/cancel",
            headers=self.auth(self.admin_token),
        )
        body = self.context().json()
        self.assertEqual(body["session"]["status"], "cancelled")
        self.assertEqual(body["monitoring"]["readiness"], "completed")
        self.assertIn(
            "session_terminal", body["monitoring"]["blocking_reasons"]
        )
        self.assertEqual(
            body["actions"],
            {
                "can_acknowledge_notice": False,
                "can_join": False,
                "can_start_monitoring": False,
                "can_restart_monitoring": False,
                "can_submit": False,
                "can_start_attempt": False,
            },
        )

    def test_context_serialization_excludes_private_fields(self):
        self.assign()
        self.join()
        self.acknowledge()
        self.start_monitoring()
        response = self.context()
        self.assertEqual(response.status_code, 200)
        body = response.json()
        keys = collect_keys(body)
        self.assertEqual(keys & FORBIDDEN_KEYS, set())
        text = str(body)
        self.assertNotIn("student@example.com", text)
        self.assertNotIn("Student One", text)
        self.assertNotIn("supervisor@example.com", text)
        self.assertNotIn("Student Two", text)
        self.assertNotIn(self.student2_id, text)
        self.assertNotIn(self.student_id, text)
        self.assertEqual(
            set(body["monitoring"].keys()),
            {
                "id",
                "status",
                "calibration_status",
                "started_at",
                "ended_at",
                "readiness",
                "blocking_reasons",
            },
        )

    def test_student_monitoring_responses_exclude_worker_fields(self):
        self.assign()
        self.join()
        self.acknowledge()
        started = self.start_monitoring()
        self.assertIn(started.status_code, (200, 201))
        started_body = started.json()
        monitoring_id = started_body["monitoring_session"]["id"]
        self.assertEqual(
            set(started_body.keys()), {"monitoring_session"}
        )
        self.assertEqual(
            set(started_body["monitoring_session"].keys()),
            {
                "id",
                "status",
                "calibration_status",
                "started_at",
                "ended_at",
            },
        )
        self.assertEqual(
            collect_keys(started_body) & FORBIDDEN_KEYS, set()
        )

        listed = asgi_request(
            self.app,
            "GET",
            "/api/v1/me/monitoring-sessions",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(collect_keys(listed.json()) & FORBIDDEN_KEYS, set())
        for item in listed.json()["items"]:
            self.assertEqual(
                set(item.keys()),
                {
                    "id",
                    "status",
                    "calibration_status",
                    "started_at",
                    "ended_at",
                },
            )

        detail = asgi_request(
            self.app,
            "GET",
            f"/api/v1/monitoring-sessions/{monitoring_id}",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(collect_keys(detail.json()) & FORBIDDEN_KEYS, set())

        stopped = asgi_request(
            self.app,
            "POST",
            f"/api/v1/monitoring-sessions/{monitoring_id}/stop",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(stopped.status_code, 200)
        self.assertEqual(collect_keys(stopped.json()) & FORBIDDEN_KEYS, set())
        self.assertIn("result", stopped.json())

        # Another student cannot read the monitoring session.
        foreign = asgi_request(
            self.app,
            "GET",
            f"/api/v1/monitoring-sessions/{monitoring_id}",
            headers=self.auth(self.student2_token),
        )
        self.assertEqual(foreign.status_code, 403)

    def test_staff_monitoring_read_keeps_operational_fields(self):
        self.assign()
        self.join()
        self.acknowledge()
        started = self.start_monitoring()
        monitoring_id = started.json()["monitoring_session"]["id"]
        response = asgi_request(
            self.app,
            "GET",
            f"/api/v1/monitoring-sessions/{monitoring_id}",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("worker_available", response.json())
        self.assertIn("worker_state", response.json())


if __name__ == "__main__":
    unittest.main()
