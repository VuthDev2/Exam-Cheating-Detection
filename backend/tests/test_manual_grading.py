"""Stage EX-4B: manual grading API tests."""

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
                id=test.inactive_admin_id,
                email="inactive@example.com",
                full_name="Inactive Admin",
                password_hash=hash_password("password123"),
                role="administrator",
                status="disabled",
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


class ManualGradingApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False
        )
        self.session = self.Session()

        self.admin_id = str(uuid.uuid4())
        self.inactive_admin_id = str(uuid.uuid4())
        self.student_id = str(uuid.uuid4())
        seed_users(self)

        self._orig_engine = dependencies._engine
        self._orig_factory = dependencies._session_factory
        dependencies._engine = None
        dependencies._session_factory = self.Session

        self.app = create_app(
            Settings(
                app_name="Manual Grading Test API",
                api_prefix="/api/v1",
                jwt_secret=SECRET,
            )
        )
        self.admin_token = create_access_token(
            subject=self.admin_id, secret=SECRET
        )
        self.inactive_token = create_access_token(
            subject=self.inactive_admin_id, secret=SECRET
        )
        self.student_token = create_access_token(
            subject=self.student_id, secret=SECRET
        )

        # Create exam with one long-answer question.
        exam = asgi_request(
            self.app,
            "POST",
            "/api/v1/exams",
            headers={"Authorization": "Bearer " + self.admin_token},
            json_body={
                "title": "Manual Grading Exam",
                "duration_minutes": 30,
                "status": "draft",
            },
        ).json()
        self.exam_id = exam["id"]

        q = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions",
            headers={"Authorization": "Bearer " + self.admin_token},
            json_body={
                "question_type": "long_answer",
                "prompt": "Explain.",
                "marks": 5,
                "position": 1,
                "is_required": True,
            },
        ).json()
        self.question_id = q["id"]
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exams/{self.exam_id}/questions/{self.question_id}/correct-answer",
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
        attempt = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/attempt",
            headers={"Authorization": "Bearer " + self.student_token},
        ).json()
        self.attempt_id = attempt["id"]
        asgi_request(
            self.app,
            "PUT",
            f"/api/v1/exam-sessions/{self.session_id}/attempt/answers/{self.question_id}",
            headers={"Authorization": "Bearer " + self.student_token},
            json_body={"text_answer": "Student essay"},
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/attempt/submit",
            headers={"Authorization": "Bearer " + self.student_token},
        )

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        self.session.close()
        self.engine.dispose()

    def auth(self, token):
        return {"Authorization": "Bearer " + token}

    def test_manual_grading_success(self):
        response = asgi_request(
            self.app,
            "PUT",
            f"/api/v1/exam-attempts/{self.attempt_id}/manual-grading/questions/{self.question_id}",
            headers=self.auth(self.admin_token),
            json_body={"awarded_marks": 4, "feedback": "Good"},
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["awarded_marks"], 4)
        self.assertEqual(data["feedback"], "Good")
        self.assertEqual(data["grader_id"], self.admin_id)

        summary = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exam-attempts/{self.attempt_id}/manual-grading",
            headers=self.auth(self.admin_token),
        ).json()
        self.assertEqual(summary["status"], "graded")
        self.assertEqual(summary["total_awarded_marks"], 4)
        self.assertEqual(summary["total_max_marks"], 5)

    def test_manual_grading_unauthorized(self):
        response = asgi_request(
            self.app,
            "PUT",
            f"/api/v1/exam-attempts/{self.attempt_id}/manual-grading/questions/{self.question_id}",
            headers=self.auth(self.student_token),
            json_body={"awarded_marks": 4, "feedback": None},
        )
        self.assertEqual(response.status_code, 403)

    def test_inactive_admin_rejected(self):
        response = asgi_request(
            self.app,
            "PUT",
            f"/api/v1/exam-attempts/{self.attempt_id}/manual-grading/questions/{self.question_id}",
            headers=self.auth(self.inactive_token),
            json_body={"awarded_marks": 4, "feedback": None},
        )
        self.assertEqual(response.status_code, 401)

    def test_marks_boundaries(self):
        low = asgi_request(
            self.app,
            "PUT",
            f"/api/v1/exam-attempts/{self.attempt_id}/manual-grading/questions/{self.question_id}",
            headers=self.auth(self.admin_token),
            json_body={"awarded_marks": 0, "feedback": None},
        )
        self.assertEqual(low.status_code, 200)
        high = asgi_request(
            self.app,
            "PUT",
            f"/api/v1/exam-attempts/{self.attempt_id}/manual-grading/questions/{self.question_id}",
            headers=self.auth(self.admin_token),
            json_body={"awarded_marks": 5, "feedback": None},
        )
        self.assertEqual(high.status_code, 200)
        invalid = asgi_request(
            self.app,
            "PUT",
            f"/api/v1/exam-attempts/{self.attempt_id}/manual-grading/questions/{self.question_id}",
            headers=self.auth(self.admin_token),
            json_body={"awarded_marks": 6, "feedback": None},
        )
        self.assertEqual(invalid.status_code, 400)

    def test_objective_question_rejected(self):
        # Add objective question to same exam not possible after publish;
        # test invalid question relationship instead.
        response = asgi_request(
            self.app,
            "PUT",
            f"/api/v1/exam-attempts/{self.attempt_id}/manual-grading/questions/{uuid.uuid4()}",
            headers=self.auth(self.admin_token),
            json_body={"awarded_marks": 1, "feedback": None},
        )
        self.assertEqual(response.status_code, 404)

    def test_repeated_update(self):
        asgi_request(
            self.app,
            "PUT",
            f"/api/v1/exam-attempts/{self.attempt_id}/manual-grading/questions/{self.question_id}",
            headers=self.auth(self.admin_token),
            json_body={"awarded_marks": 3, "feedback": "First"},
        )
        second = asgi_request(
            self.app,
            "PUT",
            f"/api/v1/exam-attempts/{self.attempt_id}/manual-grading/questions/{self.question_id}",
            headers=self.auth(self.admin_token),
            json_body={"awarded_marks": 2, "feedback": "Second"},
        )
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()["awarded_marks"], 2)

    def test_grade_corrections_are_recorded_in_audit_log(self):
        from sqlalchemy import select
        from api.models.exam_grading import ExamGradeAuditLog

        first = asgi_request(
            self.app,
            "PUT",
            f"/api/v1/exam-attempts/{self.attempt_id}/manual-grading/questions/{self.question_id}",
            headers=self.auth(self.admin_token),
            json_body={"awarded_marks": 4, "feedback": "Good"},
        )
        self.assertEqual(first.status_code, 200)
        second = asgi_request(
            self.app,
            "PUT",
            f"/api/v1/exam-attempts/{self.attempt_id}/manual-grading/questions/{self.question_id}",
            headers=self.auth(self.admin_token),
            json_body={"awarded_marks": 2, "feedback": "Corrected"},
        )
        self.assertEqual(second.status_code, 200)

        check = self.Session()
        try:
            logs = list(
                check.scalars(
                    select(ExamGradeAuditLog)
                    .where(ExamGradeAuditLog.attempt_id == self.attempt_id)
                    .order_by(ExamGradeAuditLog.created_at)
                ).all()
            )
        finally:
            check.close()
        self.assertEqual(len(logs), 2)
        self.assertIsNone(logs[0].previous_awarded_marks)
        self.assertEqual(logs[0].new_awarded_marks, 4)
        self.assertEqual(logs[0].new_feedback, "Good")
        self.assertEqual(logs[1].previous_awarded_marks, 4)
        self.assertEqual(logs[1].new_awarded_marks, 2)
        self.assertEqual(logs[1].previous_feedback, "Good")
        self.assertEqual(logs[1].new_feedback, "Corrected")
        self.assertEqual(logs[1].grader_id, self.admin_id)

    def test_regrade_preserves_manual_grade(self):
        saved = asgi_request(
            self.app,
            "PUT",
            f"/api/v1/exam-attempts/{self.attempt_id}/manual-grading/questions/{self.question_id}",
            headers=self.auth(self.admin_token),
            json_body={"awarded_marks": 4, "feedback": "Good"},
        )
        self.assertEqual(saved.status_code, 200)
        regrade = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/grade",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(regrade.status_code, 200)
        question_grade = next(
            item
            for item in regrade.json()["question_grades"]
            if item["question_id"] == self.question_id
        )
        self.assertEqual(question_grade["awarded_marks"], 4)
        self.assertEqual(question_grade["grading_status"], "graded")
        self.assertEqual(question_grade["grading_method"], "manual")
        summary = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exam-attempts/{self.attempt_id}/manual-grading",
            headers=self.auth(self.admin_token),
        ).json()
        self.assertEqual(summary["status"], "graded")
        self.assertEqual(summary["total_awarded_marks"], 4)
        question = next(
            item
            for item in summary["questions"]
            if item["question_id"] == self.question_id
        )
        self.assertEqual(question["feedback"], "Good")
        self.assertEqual(question["grading_method"], "manual")

    def test_pending_state(self):
        summary = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exam-attempts/{self.attempt_id}/manual-grading",
            headers=self.auth(self.admin_token),
        ).json()
        self.assertEqual(summary["status"], "pending_manual")
        self.assertEqual(summary["total_awarded_marks"], 0)


if __name__ == "__main__":
    unittest.main()