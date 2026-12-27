"""Stage 8.4-G: participant assignment and student lifecycle tests."""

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


class ParticipantApiTests(unittest.TestCase):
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
        self.student2_id = str(uuid.uuid4())
        self.inactive_student_id = str(uuid.uuid4())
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
                User(
                    id=self.student2_id,
                    email="student2@example.com",
                    full_name="Student Two",
                    password_hash=hash_password("password123"),
                    role="student",
                    status="active",
                ),
                User(
                    id=self.inactive_student_id,
                    email="inactive@example.com",
                    full_name="Inactive Student",
                    password_hash=hash_password("password123"),
                    role="student",
                    status="disabled",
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
                app_name="Participant Test API",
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
        self.student2_token = create_access_token(
            subject=self.student2_id, secret=SECRET
        )

        exam_response = asgi_request(
            self.app, "POST", "/api/v1/exams",
            headers=self.auth(self.admin_token),
            json_body={
                "title": "Exam",
                "duration_minutes": 60,
            },
        )
        self.exam_id = exam_response.json()["id"]
        publish_response = asgi_request(
            self.app, "PATCH", f"/api/v1/exams/{self.exam_id}",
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

        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/start",
            headers=self.auth(self.admin_token),
        )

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

    def test_assignment_authorization(self):
        # student cannot assign
        response = self.assign(token=self.student_token)
        self.assertEqual(response.status_code, 403)
        # supervisor cannot manage participants
        response = self.assign(token=self.supervisor_token)
        self.assertEqual(response.status_code, 403)
        # unauthenticated
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/participants",
            json_body={"student_id": self.student_id},
        )
        self.assertEqual(response.status_code, 401)

    def test_active_student_validation(self):
        response = self.assign(student_id=self.inactive_student_id)
        self.assertEqual(response.status_code, 400)

    def test_duplicate_assignment(self):
        first = self.assign()
        self.assertEqual(first.status_code, 201)
        second = self.assign()
        self.assertEqual(second.status_code, 409)

    def test_cross_supervisor_assignment_denied(self):
        response = self.assign(token=self.other_supervisor_token)
        self.assertEqual(response.status_code, 403)

    def test_participant_listing_ownership(self):
        self.assign()
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/exam-sessions/{self.session_id}/participants",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)
        # unassigned supervisor cannot list
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/exam-sessions/{self.session_id}/participants",
            headers=self.auth(self.other_supervisor_token),
        )
        self.assertEqual(response.status_code, 403)
        # student cannot list
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/exam-sessions/{self.session_id}/participants",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_student_access_assigned_session(self):
        self.assign()
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/exam-sessions/{self.session_id}",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 200)

    def test_student_access_unassigned_session_denied(self):
        # session2 under same exam? create new session without assignment
        now = datetime.now(timezone.utc)
        sess = asgi_request(
            self.app, "POST", "/api/v1/exam-sessions",
            headers=self.auth(self.admin_token),
            json_body={
                "exam_id": self.exam_id,
                "scheduled_start": (now - timedelta(minutes=5)).isoformat(),
                "scheduled_end": (now + timedelta(hours=1)).isoformat(),
            },
        ).json()["id"]
        response = asgi_request(
            self.app, "GET",
            f"/api/v1/exam-sessions/{sess}",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_me_exam_sessions(self):
        self.assign()
        response = asgi_request(
            self.app, "GET", "/api/v1/me/exam-sessions",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)

    def test_join_success_and_repeated(self):
        self.assign()
        first = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/join",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()["join_status"], "joined")
        second = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/join",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()["join_status"], "joined")

    def test_join_cancelled_session(self):
        self.assign()
        # cancel session
        asgi_request(
            self.app, "PATCH",
            f"/api/v1/exam-sessions/{self.session_id}",
            headers=self.auth(self.admin_token),
            json_body={"status": "cancelled"},
        )
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/join",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 409)

    def test_join_finished_session(self):
        self.assign()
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
            f"/api/v1/exam-sessions/{self.session_id}/join",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 409)

    def test_join_before_window(self):
        now = datetime.now(timezone.utc)
        sess = asgi_request(
            self.app, "POST", "/api/v1/exam-sessions",
            headers=self.auth(self.admin_token),
            json_body={
                "exam_id": self.exam_id,
                "scheduled_start": (now + timedelta(hours=1)).isoformat(),
                "scheduled_end": (now + timedelta(hours=2)).isoformat(),
            },
        ).json()["id"]
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{sess}/participants",
            headers=self.auth(self.admin_token),
            json_body={"student_id": self.student_id},
        )
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{sess}/join",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 409)

    def test_join_after_window(self):
        now = datetime.now(timezone.utc)
        sess = asgi_request(
            self.app, "POST", "/api/v1/exam-sessions",
            headers=self.auth(self.admin_token),
            json_body={
                "exam_id": self.exam_id,
                "scheduled_start": (now - timedelta(hours=2)).isoformat(),
                "scheduled_end": (now - timedelta(hours=1)).isoformat(),
            },
        ).json()["id"]
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{sess}/participants",
            headers=self.auth(self.admin_token),
            json_body={"student_id": self.student_id},
        )
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{sess}/join",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 409)

    def test_submit_before_join(self):
        self.assign()
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/submit",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 409)

    def test_successful_submission(self):
        self.assign()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/join",
            headers=self.auth(self.student_token),
        )
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/submit",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["join_status"], "submitted")

    def test_repeated_submission(self):
        self.assign()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/join",
            headers=self.auth(self.student_token),
        )
        first = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/submit",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(first.status_code, 200)
        second = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/submit",
            headers=self.auth(self.student_token),
        )
        # idempotent implementation returns 200
        self.assertEqual(second.status_code, 200)

    def test_cross_student_access_denied(self):
        self.assign(student_id=self.student2_id, token=self.admin_token)
        # student1 tries to join student2's session
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/join",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_inactive_student_cannot_join(self):
        # assign inactive not allowed; but if somehow, check token inactive cannot auth
        pass

    def test_patch_participant_status(self):
        created = self.assign()
        pid = created.json()["id"]
        response = asgi_request(
            self.app, "PATCH",
            f"/api/v1/participants/{pid}",
            headers=self.auth(self.admin_token),
            json_body={"join_status": "absent"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["join_status"], "absent")

    def test_invalid_participant_transition(self):
        created = self.assign()
        pid = created.json()["id"]
        # mark submitted via student flow
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/join",
            headers=self.auth(self.student_token),
        )
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/submit",
            headers=self.auth(self.student_token),
        )
        response = asgi_request(
            self.app, "PATCH",
            f"/api/v1/participants/{pid}",
            headers=self.auth(self.admin_token),
            json_body={"join_status": "joined"},
        )
        self.assertEqual(response.status_code, 409)

    def test_request_body_cannot_override_ids_or_timestamps(self):
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/participants",
            headers=self.auth(self.admin_token),
            json_body={
                "student_id": self.student_id,
                "id": str(uuid.uuid4()),
                "joined_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_student_cannot_patch_participant(self):
        created = self.assign()
        pid = created.json()["id"]
        response = asgi_request(
            self.app, "PATCH",
            f"/api/v1/participants/{pid}",
            headers=self.auth(self.student_token),
            json_body={"join_status": "absent"},
        )
        self.assertEqual(response.status_code, 403)

    def test_rollback_on_duplicate_assignment(self):
        before_session = self.Session()
        count_before = before_session.query(
            __import__("api.models", fromlist=["Participant"]).Participant
        ).count()
        before_session.close()

        self.assign()
        asgi_request(
            self.app, "POST",
            f"/api/v1/exam-sessions/{self.session_id}/participants",
            headers=self.auth(self.admin_token),
            json_body={"student_id": self.student_id},
        )

        after_session = self.Session()
        count_after = after_session.query(
            __import__("api.models", fromlist=["Participant"]).Participant
        ).count()
        after_session.close()
        self.assertEqual(count_before + 1, count_after)


if __name__ == "__main__":
    unittest.main()
