"""Stage EX-4A: automatic grading API tests."""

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
        ]
    )
    test.session.commit()
    test.session.close()


class GradingApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False
        )
        self.session = self.Session()

        self.admin_id = str(uuid.uuid4())
        self.student_id = str(uuid.uuid4())
        seed_users(self)

        self._orig_engine = dependencies._engine
        self._orig_factory = dependencies._session_factory
        dependencies._engine = None
        dependencies._session_factory = self.Session

        self.app = create_app(
            Settings(
                app_name="Grading Test API",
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

        # Create and publish exam.
        exam = asgi_request(
            self.app,
            "POST",
            "/api/v1/exams",
            headers={"Authorization": "Bearer " + self.admin_token},
            json_body={
                "title": "Grading Exam",
                "duration_minutes": 30,
                "status": "draft",
            },
        ).json()
        self.exam_id = exam["id"]

        # Create questions.
        mc = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions",
            headers={"Authorization": "Bearer " + self.admin_token},
            json_body={
                "question_type": "multiple_choice",
                "prompt": "MC",
                "marks": 2,
                "position": 1,
                "is_required": True,
            },
        ).json()
        self.mc_id = mc["id"]
        opt = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{self.mc_id}/options",
            headers={"Authorization": "Bearer " + self.admin_token},
            json_body={"option_text": "A", "position": 1},
        ).json()
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{self.mc_id}/correct-answer",
            headers={"Authorization": "Bearer " + self.admin_token},
            json_body={
                "correct_option_ids": [opt["id"]],
                "requires_manual_grading": False,
            },
        )

        tf = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions",
            headers={"Authorization": "Bearer " + self.admin_token},
            json_body={
                "question_type": "true_false",
                "prompt": "TF",
                "marks": 1,
                "position": 2,
                "is_required": True,
            },
        ).json()
        self.tf_id = tf["id"]
        t_opt = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{self.tf_id}/options",
            headers={"Authorization": "Bearer " + self.admin_token},
            json_body={"option_text": "True", "position": 1},
        ).json()
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{self.tf_id}/options",
            headers={"Authorization": "Bearer " + self.admin_token},
            json_body={"option_text": "False", "position": 2},
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{self.tf_id}/correct-answer",
            headers={"Authorization": "Bearer " + self.admin_token},
            json_body={
                "correct_option_ids": [t_opt["id"]],
                "requires_manual_grading": False,
            },
        )

        sa = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions",
            headers={"Authorization": "Bearer " + self.admin_token},
            json_body={
                "question_type": "short_answer",
                "prompt": "SA",
                "marks": 3,
                "position": 3,
                "is_required": True,
            },
        ).json()
        self.sa_id = sa["id"]
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{self.sa_id}/correct-answer",
            headers={"Authorization": "Bearer " + self.admin_token},
            json_body={
                "accepted_text_answers": ["4", "four"],
                "requires_manual_grading": False,
            },
        )

        la = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions",
            headers={"Authorization": "Bearer " + self.admin_token},
            json_body={
                "question_type": "long_answer",
                "prompt": "LA",
                "marks": 5,
                "position": 4,
                "is_required": True,
            },
        ).json()
        self.la_id = la["id"]
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{self.la_id}/correct-answer",
            headers={"Authorization": "Bearer " + self.admin_token},
            json_body={"requires_manual_grading": True},
        )

        asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exams/{self.exam_id}",
            headers={"Authorization": "Bearer " + self.admin_token},
            json_body={"status": "published"},
        )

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
            headers={"Authorization": "Bearer " + self.student_token},
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers={"Authorization": "Bearer " + self.student_token},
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

        # Student creates attempt and answers.
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/attempt",
            headers={"Authorization": "Bearer " + self.student_token},
        )
        asgi_request(
            self.app,
            "PUT",
            f"/api/v1/exam-sessions/{self.session_id}/attempt/answers/{self.mc_id}",
            headers={"Authorization": "Bearer " + self.student_token},
            json_body={"selected_option_ids": [opt["id"]]},
        )
        asgi_request(
            self.app,
            "PUT",
            f"/api/v1/exam-sessions/{self.session_id}/attempt/answers/{self.tf_id}",
            headers={"Authorization": "Bearer " + self.student_token},
            json_body={"selected_option_ids": [t_opt["id"]]},
        )
        asgi_request(
            self.app,
            "PUT",
            f"/api/v1/exam-sessions/{self.session_id}/attempt/answers/{self.sa_id}",
            headers={"Authorization": "Bearer " + self.student_token},
            json_body={"text_answer": "  FOUR  "},
        )
        asgi_request(
            self.app,
            "PUT",
            f"/api/v1/exam-sessions/{self.session_id}/attempt/answers/{self.la_id}",
            headers={"Authorization": "Bearer " + self.student_token},
            json_body={"text_answer": "Essay response"},
        )
        submit = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/attempt/submit",
            headers={"Authorization": "Bearer " + self.student_token},
        ).json()
        self.attempt_id = submit["id"]

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        self.session.close()
        self.engine.dispose()

    def auth(self, token):
        return {"Authorization": "Bearer " + token}

    def test_grading_scores(self):
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/grade",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["total_awarded_marks"], 2 + 1 + 3)
        self.assertEqual(data["total_max_marks"], 2 + 1 + 3 + 5)
        self.assertEqual(data["status"], "partially_graded")
        # Long answer pending.
        la_grade = [
            item for item in data["question_grades"]
            if item["question_id"] == self.la_id
        ][0]
        self.assertEqual(la_grade["grading_status"], "pending_manual")
        self.assertIsNone(la_grade["awarded_marks"])

    def test_grading_idempotent(self):
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/grade",
            headers=self.auth(self.admin_token),
        )
        second = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/grade",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(second.status_code, 200)

    def test_grading_requires_admin(self):
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/grade",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_unanswered_objective_and_short_answer_score_zero(self):
        # New session for the same exam; the student submits with no answers.
        session = asgi_request(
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
        session_id = session["id"]
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{session_id}/start",
            headers=self.auth(self.admin_token),
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{session_id}/participants",
            headers=self.auth(self.admin_token),
            json_body={"student_id": self.student_id},
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{session_id}/join",
            headers=self.auth(self.student_token),
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.student_token),
            json_body={"notice_version": "1"},
        )
        fixture = self.Session()
        participant = fixture.query(Participant).filter_by(
            exam_session_id=session_id, student_id=self.student_id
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
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{session_id}/attempt",
            headers=self.auth(self.student_token),
        )
        submitted = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{session_id}/attempt/submit",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(submitted.status_code, 200)
        attempt_id = submitted.json()["id"]

        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{attempt_id}/grade",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["total_awarded_marks"], 0)
        self.assertEqual(data["total_max_marks"], 2 + 1 + 3 + 5)
        self.assertEqual(data["status"], "partially_graded")
        grades = {item["question_id"]: item for item in data["question_grades"]}
        for question_id in (self.mc_id, self.tf_id, self.sa_id):
            grade = grades[question_id]
            self.assertEqual(grade["awarded_marks"], 0)
            self.assertEqual(grade["grading_status"], "graded")
            self.assertEqual(grade["grading_method"], "automatic")
        self.assertEqual(grades[self.la_id]["grading_status"], "pending_manual")
        self.assertIsNone(grades[self.la_id]["awarded_marks"])

    def test_grading_missing_config(self):
        # Create another exam/question without correct answer, submit, grade.
        exam = asgi_request(
            self.app,
            "POST",
            "/api/v1/exams",
            headers=self.auth(self.admin_token),
            json_body={
                "title": "No Config",
                "duration_minutes": 10,
                "status": "draft",
            },
        ).json()
        q = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{exam['id']}/questions",
            headers=self.auth(self.admin_token),
            json_body={
                "question_type": "short_answer",
                "prompt": "SA",
                "marks": 1,
                "position": 1,
                "is_required": True,
            },
        ).json()
        asgi_request(
            self.app,
            "PATCH",
            f"/api/v1/exams/{exam['id']}",
            headers=self.auth(self.admin_token),
            json_body={"status": "published"},
        )
        sess = asgi_request(
            self.app,
            "POST",
            "/api/v1/exam-sessions",
            headers=self.auth(self.admin_token),
            json_body={
                "exam_id": exam["id"],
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
                started_at=datetime.now(timezone.utc),
            )
        )
        fixture.commit()
        fixture.close()
        att = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{sess['id']}/attempt",
            headers=self.auth(self.student_token),
        ).json()
        submit_resp = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{sess['id']}/attempt/submit",
            headers=self.auth(self.student_token),
        )
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{att['id']}/grade",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 409)


if __name__ == "__main__":
    unittest.main()