"""Stage 8.4-F: exam and exam-session API tests."""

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


class ExamApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False
        )
        self.session = self.Session()

        self.admin_id = str(uuid.uuid4())
        self.supervisor_id = str(uuid.uuid4())
        self.other_supervisor_id = str(uuid.uuid4())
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
                    id=self.other_supervisor_id,
                    email="other@example.com",
                    full_name="Other Supervisor",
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
                app_name="Exam Test API",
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
        self.other_supervisor_token = create_access_token(
            subject=self.other_supervisor_id, secret=SECRET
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

    def create_exam(self, token=None, **overrides):
        payload = {
            "title": "Exam",
            "duration_minutes": 60,
            "status": "draft",
        }
        payload.update(overrides)
        return asgi_request(
            self.app,
            "POST",
            "/api/v1/exams",
            headers=self.auth(token or self.supervisor_token),
            json_body=payload,
        )

    def test_student_cannot_list_exams(self):
        response = asgi_request(
            self.app, "GET", "/api/v1/exams",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_unauthenticated_cannot_list_exams(self):
        response = asgi_request(self.app, "GET", "/api/v1/exams")
        self.assertEqual(response.status_code, 401)

    def test_supervisor_creates_exam(self):
        response = self.create_exam()
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["title"], "Exam")
        self.assertEqual(data["created_by"], self.supervisor_id)
        self.assertNotIn("password_hash", data)

    def test_admin_lists_all_supervisor_sees_owned(self):
        self.create_exam()
        other_exam = self.create_exam(
            token=self.other_supervisor_token, title="Other Exam"
        )
        self.assertEqual(other_exam.status_code, 201)

        admin_response = asgi_request(
            self.app, "GET", "/api/v1/exams",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(admin_response.status_code, 200)
        self.assertEqual(admin_response.json()["total"], 2)

        supervisor_response = asgi_request(
            self.app, "GET", "/api/v1/exams",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(supervisor_response.status_code, 200)
        self.assertEqual(supervisor_response.json()["total"], 1)
        self.assertEqual(
            supervisor_response.json()["items"][0]["title"], "Exam"
        )

    def test_cross_supervisor_get_denied(self):
        created = self.create_exam(
            token=self.other_supervisor_token, title="Other Exam"
        )
        exam_id = created.json()["id"]
        response = asgi_request(
            self.app, "GET", f"/api/v1/exams/{exam_id}",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_cross_supervisor_update_denied(self):
        created = self.create_exam(
            token=self.other_supervisor_token, title="Other Exam"
        )
        exam_id = created.json()["id"]
        response = asgi_request(
            self.app, "PATCH", f"/api/v1/exams/{exam_id}",
            headers=self.auth(self.supervisor_token),
            json_body={"title": "Changed"},
        )
        self.assertEqual(response.status_code, 403)

    def test_cross_supervisor_delete_denied(self):
        created = self.create_exam(
            token=self.other_supervisor_token, title="Other Exam"
        )
        exam_id = created.json()["id"]
        response = asgi_request(
            self.app, "DELETE", f"/api/v1/exams/{exam_id}",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_missing_exam_returns_404(self):
        response = asgi_request(
            self.app, "GET", f"/api/v1/exams/{uuid.uuid4()}",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 404)

    def test_invalid_duration_rejected(self):
        response = self.create_exam(duration_minutes=0)
        self.assertEqual(response.status_code, 422)

    def test_invalid_status_rejected(self):
        response = self.create_exam(status="archivedd")
        self.assertEqual(response.status_code, 422)

    def test_invalid_schedule_rejected(self):
        now = datetime.now(timezone.utc)
        response = self.create_exam(
            scheduled_start=now.isoformat(),
            scheduled_end=(now - timedelta(hours=1)).isoformat(),
        )
        self.assertEqual(response.status_code, 422)

    def test_unexpected_field_rejected(self):
        response = asgi_request(
            self.app, "POST", "/api/v1/exams",
            headers=self.auth(self.supervisor_token),
            json_body={
                "title": "Exam",
                "duration_minutes": 60,
                "created_by": str(uuid.uuid4()),
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_update_exam(self):
        created = self.create_exam()
        exam_id = created.json()["id"]
        response = asgi_request(
            self.app, "PATCH", f"/api/v1/exams/{exam_id}",
            headers=self.auth(self.supervisor_token),
            json_body={
                "title": "Updated Exam",
                "status": "published",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["title"], "Updated Exam")
        self.assertEqual(response.json()["status"], "published")

    def test_delete_exam_without_sessions(self):
        created = self.create_exam()
        exam_id = created.json()["id"]
        response = asgi_request(
            self.app, "DELETE", f"/api/v1/exams/{exam_id}",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 204)
        followup = asgi_request(
            self.app, "GET", f"/api/v1/exams/{exam_id}",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(followup.status_code, 404)

    def test_delete_exam_with_session_conflicts(self):
        created = self.create_exam()
        exam_id = created.json()["id"]
        session_response = asgi_request(
            self.app, "POST", "/api/v1/exam-sessions",
            headers=self.auth(self.supervisor_token),
            json_body={
                "exam_id": exam_id,
                "scheduled_start": (
                    datetime.now(timezone.utc)
                    + timedelta(days=1)
                ).isoformat(),
                "scheduled_end": (
                    datetime.now(timezone.utc)
                    + timedelta(days=1, hours=1)
                ).isoformat(),
            },
        )
        self.assertEqual(session_response.status_code, 201)
        response = asgi_request(
            self.app, "DELETE", f"/api/v1/exams/{exam_id}",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 409)

    def test_pagination(self):
        for index in range(3):
            self.create_exam(title=f"Exam {index}")
        response = asgi_request(
            self.app, "GET", "/api/v1/exams?limit=2&offset=1",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["items"]), 2)
        self.assertEqual(response.json()["total"], 3)
        self.assertEqual(response.json()["limit"], 2)
        self.assertEqual(response.json()["offset"], 1)


class ExamSessionApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False
        )
        self.session = self.Session()

        self.admin_id = str(uuid.uuid4())
        self.supervisor_id = str(uuid.uuid4())
        self.other_supervisor_id = str(uuid.uuid4())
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
                    id=self.other_supervisor_id,
                    email="other@example.com",
                    full_name="Other Supervisor",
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
                app_name="Exam Session Test API",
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
        self.other_supervisor_token = create_access_token(
            subject=self.other_supervisor_id, secret=SECRET
        )
        self.student_token = create_access_token(
            subject=self.student_id, secret=SECRET
        )

        exam_response = asgi_request(
            self.app, "POST", "/api/v1/exams",
            headers=self.auth(self.supervisor_token),
            json_body={
                "title": "Exam",
                "duration_minutes": 60,
            },
        )
        self.exam_id = exam_response.json()["id"]

    def auth(self, token):
        return {"Authorization": "Bearer " + token}

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        self.engine.dispose()

    def create_session(self, token=None, **overrides):
        now = datetime.now(timezone.utc) + timedelta(days=1)
        payload = {
            "exam_id": self.exam_id,
            "scheduled_start": now.isoformat(),
            "scheduled_end": (now + timedelta(hours=1)).isoformat(),
        }
        payload.update(overrides)
        return asgi_request(
            self.app,
            "POST",
            "/api/v1/exam-sessions",
            headers=self.auth(token or self.supervisor_token),
            json_body=payload,
        )

    def test_student_cannot_list_sessions(self):
        response = asgi_request(
            self.app, "GET", "/api/v1/exam-sessions",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_create_session_for_owned_exam(self):
        response = self.create_session()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["exam_id"], self.exam_id)

    def test_create_session_for_unowned_exam_denied(self):
        other_exam = asgi_request(
            self.app, "POST", "/api/v1/exams",
            headers=self.auth(self.other_supervisor_token),
            json_body={
                "title": "Other Exam",
                "duration_minutes": 60,
            },
        ).json()["id"]
        response = self.create_session(
            token=self.supervisor_token, exam_id=other_exam
        )
        self.assertEqual(response.status_code, 403)

    def test_create_session_invalid_exam(self):
        response = self.create_session(exam_id=str(uuid.uuid4()))
        self.assertEqual(response.status_code, 404)

    def test_invalid_schedule_rejected(self):
        now = datetime.now(timezone.utc) + timedelta(days=1)
        response = self.create_session(
            scheduled_start=(now + timedelta(hours=1)).isoformat(),
            scheduled_end=now.isoformat(),
        )
        self.assertEqual(response.status_code, 422)

    def test_invalid_status_rejected(self):
        response = self.create_session(status="paused")
        self.assertEqual(response.status_code, 422)

    def test_cross_supervisor_session_access_denied(self):
        session_id = self.create_session().json()["id"]
        other_exam = asgi_request(
            self.app, "POST", "/api/v1/exams",
            headers=self.auth(self.other_supervisor_token),
            json_body={
                "title": "Other Exam",
                "duration_minutes": 60,
            },
        ).json()["id"]
        # Manually reassign not allowed; instead create session under
        # other supervisor and access as first supervisor.
        other_session = asgi_request(
            self.app, "POST", "/api/v1/exam-sessions",
            headers=self.auth(self.other_supervisor_token),
            json_body={
                "exam_id": other_exam,
                "scheduled_start": (
                    datetime.now(timezone.utc) + timedelta(days=1)
                ).isoformat(),
                "scheduled_end": (
                    datetime.now(timezone.utc)
                    + timedelta(days=1, hours=1)
                ).isoformat(),
            },
        ).json()["id"]
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/exam-sessions/{other_session}",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_update_session(self):
        session_id = self.create_session().json()["id"]
        response = asgi_request(
            self.app, "PATCH",
            f"/api/v1/exam-sessions/{session_id}",
            headers=self.auth(self.supervisor_token),
            json_body={"status": "cancelled"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "cancelled")

    def test_delete_session_without_participants(self):
        session_id = self.create_session().json()["id"]
        response = asgi_request(
            self.app, "DELETE",
            f"/api/v1/exam-sessions/{session_id}",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 204)

    def test_pagination_and_filter(self):
        for _ in range(3):
            self.create_session()
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/exam-sessions?exam_id={self.exam_id}&limit=2&offset=1",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["items"]), 2)
        self.assertEqual(response.json()["total"], 3)


if __name__ == "__main__":
    unittest.main()
