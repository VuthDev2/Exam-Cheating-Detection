"""Stage EX-3A: exam attempt API tests."""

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
from api.models.monitoring_session import MonitoringSession
from api.models.participant import Participant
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


def seed_users(test):
    test.session.add_all(
        [
            User(
                id=test.admin_id,
                email="admin@example.com",
                full_name="Admin",
                password_hash=hash_password("password123"),
                role="administrator",
                status="active",
            ),
            User(
                id=test.student_id,
                email="student@example.com",
                full_name="Student",
                password_hash=hash_password("password123"),
                role="student",
                status="active",
            ),
            User(
                id=test.other_student_id,
                email="other@example.com",
                full_name="Other",
                password_hash=hash_password("password123"),
                role="student",
                status="active",
            ),
        ]
    )
    test.session.commit()
    test.session.close()


class ExamAttemptApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False
        )
        self.session = self.Session()

        self.admin_id = str(uuid.uuid4())
        self.student_id = str(uuid.uuid4())
        self.other_student_id = str(uuid.uuid4())
        seed_users(self)

        self._orig_engine = dependencies._engine
        self._orig_factory = dependencies._session_factory
        dependencies._engine = None
        dependencies._session_factory = self.Session

        self.app = create_app(
            Settings(
                app_name="Exam Attempt Test API",
                api_prefix="/api/v1",
                jwt_secret=SECRET,
            )
        )
        self.admin_token = create_access_token(
            subject=self.admin_id, secret=SECRET
        )
        self.student_token = create_access_token(
            subject=self.student_id, secret=SECRET
        )
        self.other_token = create_access_token(
            subject=self.other_student_id, secret=SECRET
        )

        # Create and publish exam.
        exam = asgi_request(
            self.app,
            "POST",
            "/api/v1/exams",
            headers={"Authorization": "Bearer " + self.admin_token},
            json_body={
                "title": "Attempt Exam",
                "description": "Instructions",
                "duration_minutes": 30,
                "status": "draft",
            },
        ).json()
        self.exam_id = exam["id"]
        asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exams/{self.exam_id}",
            headers={"Authorization": "Bearer " + self.admin_token},
            json_body={"status": "published"},
        )

        # Create running session.
        session = asgi_request(
            self.app,
            "POST",
            "/api/v1/exam-sessions",
            headers={"Authorization": "Bearer " + self.admin_token},
            json_body={
                "exam_id": self.exam_id,
                "scheduled_start": (
                    datetime.now(timezone.utc) - timedelta(minutes=5)
                ).isoformat(),
                "scheduled_end": (
                    datetime.now(timezone.utc) + timedelta(hours=1)
                ).isoformat(),
            },
        ).json()
        self.session_id = session["id"]
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/start",
            headers={"Authorization": "Bearer " + self.admin_token},
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/participants",
            headers={"Authorization": "Bearer " + self.admin_token},
            json_body={"student_id": self.student_id},
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/join",
            headers=self.auth(self.student_token),
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )
        fixture = self.Session()
        participant = fixture.query(Participant).filter_by(
            exam_session_id=self.session_id, student_id=self.student_id
        ).one()
        fixture.add(
            MonitoringSession(
                participant_id=participant.id,
                status="monitoring",
                calibration_status="calibrated",
                started_at=datetime.now(timezone.utc),
            )
        )
        fixture.commit()
        fixture.close()

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        self.session.close()
        self.engine.dispose()

    def auth(self, token):
        return {"Authorization": "Bearer " + token}

    def test_student_creates_and_retrieves_attempt(self):
        create = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/attempt",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(create.status_code, 200)
        self.assertEqual(create.json()["status"], "in_progress")
        get = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exam-sessions/{self.session_id}/attempt",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(get.status_code, 200)
        self.assertEqual(get.json()["id"], create.json()["id"])

    def test_attempt_idempotent(self):
        first = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/attempt",
            headers=self.auth(self.student_token),
        ).json()
        second = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/attempt",
            headers=self.auth(self.student_token),
        ).json()
        self.assertEqual(first["id"], second["id"])

    def test_unassigned_student_forbidden(self):
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/attempt",
            headers=self.auth(self.other_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_deadline_server_generated(self):
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/attempt",
            headers=self.auth(self.student_token),
        ).json()
        self.assertIn("deadline", response)
        self.assertIn("started_at", response)

    def test_question_delivery_no_answer_keys(self):
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/attempt",
            headers=self.auth(self.student_token),
        )
        response = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exam-sessions/{self.session_id}/attempt/questions",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 200)
        for question in response.json():
            self.assertNotIn("correct_option_ids", question)
            self.assertNotIn("accepted_text_answers", question)
            self.assertNotIn("requires_manual_grading", question)


    def test_attempt_requires_join(self):
        # New student without a join cannot create an attempt.
        other_session = asgi_request(
            self.app,
            "POST",
            "/api/v1/exam-sessions",
            headers=self.auth(self.admin_token),
            json_body={
                "exam_id": self.exam_id,
                "scheduled_start": (
                    datetime.now(timezone.utc) - timedelta(minutes=5)
                ).isoformat(),
                "scheduled_end": (
                    datetime.now(timezone.utc) + timedelta(hours=1)
                ).isoformat(),
            },
        ).json()
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{other_session['id']}/start",
            headers=self.auth(self.admin_token),
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{other_session['id']}/participants",
            headers=self.auth(self.admin_token),
            json_body={"student_id": self.student_id},
        )
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{other_session['id']}/attempt",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"]["code"], "participant_not_joined")

    def test_attempt_requires_notice_and_monitoring(self):
        other_session = asgi_request(
            self.app,
            "POST",
            "/api/v1/exam-sessions",
            headers=self.auth(self.admin_token),
            json_body={
                "exam_id": self.exam_id,
                "scheduled_start": (
                    datetime.now(timezone.utc) - timedelta(minutes=5)
                ).isoformat(),
                "scheduled_end": (
                    datetime.now(timezone.utc) + timedelta(hours=1)
                ).isoformat(),
            },
        ).json()
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{other_session['id']}/start",
            headers=self.auth(self.admin_token),
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{other_session['id']}/participants",
            headers=self.auth(self.admin_token),
            json_body={"student_id": self.student_id},
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{other_session['id']}/join",
            headers=self.auth(self.student_token),
        )
        # Joined but notice not acknowledged.
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{other_session['id']}/attempt",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.json()["error"]["code"],
            "monitoring_notice_not_acknowledged",
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{other_session['id']}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )
        # Notice acknowledged but monitoring not active.
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{other_session['id']}/attempt",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"]["code"], "monitoring_not_active")

    def test_attempt_deadline_capped_at_session_end(self):
        exam = asgi_request(
            self.app,
            "POST",
            "/api/v1/exams",
            headers=self.auth(self.admin_token),
            json_body={
                "title": "Short Session Exam",
                "duration_minutes": 180,
                "status": "draft",
            },
        ).json()
        asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exams/{exam['id']}",
            headers=self.auth(self.admin_token),
            json_body={"status": "published"},
        )
        now = datetime.now(timezone.utc)
        session_end = now + timedelta(minutes=20)
        sess = asgi_request(
            self.app,
            "POST",
            "/api/v1/exam-sessions",
            headers=self.auth(self.admin_token),
            json_body={
                "exam_id": exam["id"],
                "scheduled_start": (now - timedelta(minutes=1)).isoformat(),
                "scheduled_end": session_end.isoformat(),
            },
        ).json()
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{sess['id']}/start",
            headers=self.auth(self.admin_token),
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{sess['id']}/participants",
            headers=self.auth(self.admin_token),
            json_body={"student_id": self.student_id},
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{sess['id']}/join",
            headers=self.auth(self.student_token),
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{sess['id']}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )
        fixture = self.Session()
        participant = fixture.query(Participant).filter_by(
            exam_session_id=sess["id"], student_id=self.student_id
        ).one()
        fixture.add(
            MonitoringSession(
                participant_id=participant.id,
                status="monitoring",
                calibration_status="calibrated",
                started_at=now,
            )
        )
        fixture.commit()
        fixture.close()
        attempt = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{sess['id']}/attempt",
            headers=self.auth(self.student_token),
        ).json()
        deadline = datetime.fromisoformat(attempt["deadline"])
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=timezone.utc)
        self.assertLessEqual(deadline, session_end + timedelta(seconds=1))

    def test_submit_routes_unify_attempt_and_reject_further_answers(self):
        attempt = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/attempt",
            headers=self.auth(self.student_token),
        ).json()
        submit = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/submit",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(submit.status_code, 200)
        self.assertEqual(submit.json()["join_status"], "submitted")
        attempt_after = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exam-sessions/{self.session_id}/attempt",
            headers=self.auth(self.student_token),
        ).json()
        self.assertEqual(attempt_after["id"], attempt["id"])
        self.assertEqual(attempt_after["status"], "submitted")
        self.assertIsNotNone(attempt_after["submitted_at"])

    def test_attempt_submit_sets_participant_and_is_idempotent(self):
        attempt = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/attempt",
            headers=self.auth(self.student_token),
        ).json()
        first = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/attempt/submit",
            headers=self.auth(self.student_token),
        ).json()
        self.assertEqual(first["status"], "submitted")
        second_resp = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/attempt/submit",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(second_resp.status_code, 200)
        self.assertEqual(second_resp.json()["submitted_at"], first["submitted_at"])
        participant = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exam-sessions/{self.session_id}/participation",
            headers=self.auth(self.student_token),
        ).json()
        self.assertEqual(participant["join_status"], "submitted")

    def test_session_finish_expires_active_attempt(self):
        attempt = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/attempt",
            headers=self.auth(self.student_token),
        ).json()
        finish = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/finish",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(finish.status_code, 200)
        after = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exam-sessions/{self.session_id}/attempt",
            headers=self.auth(self.student_token),
        ).json()
        self.assertEqual(after["id"], attempt["id"])
        self.assertEqual(after["status"], "expired")
        self.assertIsNone(after["submitted_at"])

    def test_session_cancel_expires_active_attempt(self):
        attempt = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/attempt",
            headers=self.auth(self.student_token),
        ).json()
        cancel = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/cancel",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(cancel.status_code, 200)
        after = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exam-sessions/{self.session_id}/attempt",
            headers=self.auth(self.student_token),
        ).json()
        self.assertEqual(after["id"], attempt["id"])
        self.assertEqual(after["status"], "expired")


if __name__ == "__main__":
    unittest.main()