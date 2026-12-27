"""Stage 8.4-F1: exam and exam-session status transition tests."""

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


class StatusTransitionTests(unittest.TestCase):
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
                app_name="Transition Test API",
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

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        self.engine.dispose()

    def auth(self, token):
        return {"Authorization": "Bearer " + token}

    def create_exam(self, status="draft"):
        response = asgi_request(
            self.app,
            "POST",
            "/api/v1/exams",
            headers=self.auth(self.admin_token),
            json_body={
                "title": "Exam",
                "duration_minutes": 60,
                "status": "draft",
            },
        )
        self.assertEqual(response.status_code, 201)
        exam_id = response.json()["id"]
        if status != "draft":
            transition = asgi_request(
                self.app,
                "PATCH",
                f"/api/v1/exams/{exam_id}",
                headers=self.auth(self.admin_token),
                json_body={"status": status},
            )
            self.assertEqual(transition.status_code, 200)
        return exam_id

    def create_session(self, exam_id, status="scheduled"):
        asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exams/{exam_id}",
            headers=self.auth(self.admin_token),
            json_body={"status": "published"},
        )
        now = datetime.now(timezone.utc) + timedelta(days=1)
        response = asgi_request(
            self.app,
            "POST",
            "/api/v1/exam-sessions",
            headers=self.auth(self.admin_token),
            json_body={
                "exam_id": exam_id,
                "scheduled_start": now.isoformat(),
                "scheduled_end": (now + timedelta(hours=1)).isoformat(),
            },
        )
        self.assertEqual(response.status_code, 201)
        session_id = response.json()["id"]
        if status == "running":
            transition = asgi_request(
                self.app,
                "PATCH",
                f"/api/v1/exam-sessions/{session_id}",
                headers=self.auth(self.admin_token),
                json_body={"status": "running"},
            )
            self.assertEqual(transition.status_code, 200)
        elif status == "finished":
            for target in ("running", "finished"):
                transition = asgi_request(
                    self.app,
                    "PATCH",
                    f"/api/v1/exam-sessions/{session_id}",
                    headers=self.auth(self.admin_token),
                    json_body={"status": target},
                )
                self.assertEqual(transition.status_code, 200)
        elif status == "cancelled":
            transition = asgi_request(
                self.app,
                "PATCH",
                f"/api/v1/exam-sessions/{session_id}",
                headers=self.auth(self.admin_token),
                json_body={"status": "cancelled"},
            )
            self.assertEqual(transition.status_code, 200)
        return session_id

    def test_exam_permitted_transitions(self):
        cases = [
            ("draft", "published"),
            ("draft", "archived"),
            ("published", "archived"),
        ]
        for old_status, new_status in cases:
            exam_id = self.create_exam(status=old_status)
            response = asgi_request(
                self.app,
                "PATCH",
                f"/api/v1/exams/{exam_id}",
                headers=self.auth(self.admin_token),
                json_body={"status": new_status},
            )
            self.assertEqual(
                response.status_code, 200, (old_status, new_status)
            )
            self.assertEqual(response.json()["status"], new_status)

    def test_exam_same_status_allowed(self):
        for status in ("draft", "published", "archived"):
            exam_id = self.create_exam(status=status)
            response = asgi_request(
                self.app,
                "PATCH",
                f"/api/v1/exams/{exam_id}",
                headers=self.auth(self.admin_token),
                json_body={"status": status},
            )
            self.assertEqual(response.status_code, 200)

    def test_exam_rejected_transitions(self):
        cases = [
            ("published", "draft"),
            ("archived", "draft"),
            ("archived", "published"),
        ]
        for old_status, new_status in cases:
            exam_id = self.create_exam(status=old_status)
            response = asgi_request(
                self.app,
                "PATCH",
                f"/api/v1/exams/{exam_id}",
                headers=self.auth(self.admin_token),
                json_body={"status": new_status},
            )
            self.assertEqual(
                response.status_code, 409, (old_status, new_status)
            )
            expected_code = (
                "exam_archived"
                if old_status == "archived"
                else "invalid_status_transition"
            )
            self.assertEqual(
                response.json()["error"]["code"],
                expected_code,
            )
            followup = asgi_request(
                self.app,
                "GET",
                f"/api/v1/exams/{exam_id}",
                headers=self.auth(self.admin_token),
            )
            self.assertEqual(
                followup.json()["status"], old_status
            )

    def test_session_permitted_transitions(self):
        cases = [
            ("scheduled", "running"),
            ("scheduled", "cancelled"),
            ("running", "finished"),
            ("running", "cancelled"),
        ]
        for old_status, new_status in cases:
            exam_id = self.create_exam()
            session_id = self.create_session(exam_id, status=old_status)
            response = asgi_request(
                self.app,
                "PATCH",
                f"/api/v1/exam-sessions/{session_id}",
                headers=self.auth(self.admin_token),
                json_body={"status": new_status},
            )
            self.assertEqual(
                response.status_code, 200, (old_status, new_status)
            )
            self.assertEqual(response.json()["status"], new_status)

    def test_session_same_status_allowed(self):
        for status in ("scheduled", "running", "finished", "cancelled"):
            exam_id = self.create_exam()
            session_id = self.create_session(exam_id, status=status)
            response = asgi_request(
                self.app,
                "PATCH",
                f"/api/v1/exam-sessions/{session_id}",
                headers=self.auth(self.admin_token),
                json_body={"status": status},
            )
            self.assertEqual(response.status_code, 200)

    def test_session_rejected_transitions(self):
        cases = [
            ("running", "scheduled"),
            ("finished", "scheduled"),
            ("finished", "running"),
            ("finished", "cancelled"),
            ("cancelled", "scheduled"),
            ("cancelled", "running"),
            ("scheduled", "finished"),
        ]
        for old_status, new_status in cases:
            exam_id = self.create_exam()
            session_id = self.create_session(
                exam_id, status=old_status
            )
            response = asgi_request(
                self.app,
                "PATCH",
                f"/api/v1/exam-sessions/{session_id}",
                headers=self.auth(self.admin_token),
                json_body={"status": new_status},
            )
            self.assertEqual(
                response.status_code, 409, (old_status, new_status)
            )
            self.assertEqual(
                response.json()["error"]["code"],
                "invalid_status_transition",
            )
            followup = asgi_request(
                self.app,
                "GET",
                f"/api/v1/exam-sessions/{session_id}",
                headers=self.auth(self.admin_token),
            )
            self.assertEqual(
                followup.json()["status"], old_status
            )

    def test_finished_session_cannot_restart(self):
        exam_id = self.create_exam()
        session_id = self.create_session(exam_id, status="finished")
        for new_status in ("scheduled", "running"):
            response = asgi_request(
                self.app,
                "PATCH",
                f"/api/v1/exam-sessions/{session_id}",
                headers=self.auth(self.admin_token),
                json_body={"status": new_status},
            )
            self.assertEqual(response.status_code, 409)

    def test_cancelled_session_cannot_restart(self):
        exam_id = self.create_exam()
        session_id = self.create_session(exam_id, status="cancelled")
        for new_status in ("scheduled", "running"):
            response = asgi_request(
                self.app,
                "PATCH",
                f"/api/v1/exam-sessions/{session_id}",
                headers=self.auth(self.admin_token),
                json_body={"status": new_status},
            )
            self.assertEqual(response.status_code, 409)

    def test_unauthorized_user_cannot_change_status(self):
        exam_id = self.create_exam()
        session_id = self.create_session(exam_id)
        response = asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exams/{exam_id}",
            headers=self.auth(self.student_token),
            json_body={"status": "published"},
        )
        self.assertEqual(response.status_code, 403)
        response = asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exam-sessions/{session_id}",
            headers=self.auth(self.student_token),
            json_body={"status": "running"},
        )
        self.assertEqual(response.status_code, 403)

    def test_archived_exam_cannot_have_new_session(self):
        exam_id = self.create_exam(status="archived")
        now = datetime.now(timezone.utc) + timedelta(days=1)
        response = asgi_request(
            self.app,
            "POST",
            "/api/v1/exam-sessions",
            headers=self.auth(self.admin_token),
            json_body={
                "exam_id": exam_id,
                "scheduled_start": now.isoformat(),
                "scheduled_end": (
                    now + timedelta(hours=1)
                ).isoformat(),
            },
        )
        self.assertEqual(response.status_code, 409)


if __name__ == "__main__":
    unittest.main()
