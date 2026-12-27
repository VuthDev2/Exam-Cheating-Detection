"""Stage EX-4C: result finalization and publication API tests."""

import os
import tempfile
import threading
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


class ResultFinalizationApiTests(unittest.TestCase):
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
                app_name="Result Test API",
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

        # Exam with one long answer.
        exam = asgi_request(
            self.app,
            "POST",
            "/api/v1/exams",
            headers={"Authorization": "Bearer " + self.admin_token},
            json_body={
                "title": "Result Exam",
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
            json_body={"text_answer": "Essay"},
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/attempt/submit",
            headers={"Authorization": "Bearer " + self.student_token},
        )
        # Manual grade.
        asgi_request(
            self.app,
            "PUT",
            f"/api/v1/exam-attempts/{self.attempt_id}/manual-grading/questions/{self.question_id}",
            headers={"Authorization": "Bearer " + self.admin_token},
            json_body={"awarded_marks": 4, "feedback": "Good"},
        )

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        self.session.close()
        self.engine.dispose()

    def auth(self, token):
        return {"Authorization": "Bearer " + token}

    def test_pending_finalization(self):
        response = asgi_request(
            self.app,
            "GET",
            "/api/v1/results/pending-finalization",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 200)
        ids = [item["attempt_id"] for item in response.json()]
        self.assertIn(self.attempt_id, ids)

    def test_finalize_result(self):
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/finalize",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["awarded_marks"], 4)
        self.assertEqual(data["max_marks"], 5)
        self.assertEqual(data["percentage"], 80.0)
        self.assertEqual(data["status"], "finalized")

    def test_finalize_idempotent(self):
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/finalize",
            headers=self.auth(self.admin_token),
        )
        second = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/finalize",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(second.status_code, 200)

    def test_finalize_requires_complete_grading(self):
        # Create another attempt without grading.
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/participants",
            headers=self.auth(self.admin_token),
            json_body={"student_id": self.other_student_id},
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/join",
            headers=self.auth(self.other_token),
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/monitoring-notice-acknowledgement",
            headers=self.auth(self.other_token),
            json_body={"notice_version": "1"},
        )
        fixture = self.Session()
        other_participant = fixture.query(Participant).filter_by(
            exam_session_id=self.session_id, student_id=self.other_student_id
        ).one()
        fixture.add(
            MonitoringSession(
                participant_id=other_participant.id,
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
            headers=self.auth(self.other_token),
        ).json()
        asgi_request(
            self.app,
            "PUT",
            f"/api/v1/exam-sessions/{self.session_id}/attempt/answers/{self.question_id}",
            headers=self.auth(self.other_token),
            json_body={"text_answer": "Essay"},
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-sessions/{self.session_id}/attempt/submit",
            headers=self.auth(self.other_token),
        )
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{attempt['id']}/finalize",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 409)

    def test_publish_result(self):
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/finalize",
            headers=self.auth(self.admin_token),
        )
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/publish",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "published")

    def test_publish_idempotent(self):
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/finalize",
            headers=self.auth(self.admin_token),
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/publish",
            headers=self.auth(self.admin_token),
        )
        second = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/publish",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(second.status_code, 200)
        publications = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exam-attempts/{self.attempt_id}/publications",
            headers=self.auth(self.admin_token),
        ).json()
        self.assertEqual(len(publications), 1)

    def test_student_unpublished_not_visible(self):
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/finalize",
            headers=self.auth(self.admin_token),
        )
        response = asgi_request(
            self.app,
            "GET",
            f"/api/v1/me/results/{self.attempt_id}",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 404)

    def test_student_published_visible(self):
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/finalize",
            headers=self.auth(self.admin_token),
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/publish",
            headers=self.auth(self.admin_token),
        )
        list_response = asgi_request(
            self.app,
            "GET",
            "/api/v1/me/results",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(list_response.status_code, 200)
        ids = [item["attempt_id"] for item in list_response.json()]
        self.assertIn(self.attempt_id, ids)
        detail = asgi_request(
            self.app,
            "GET",
            f"/api/v1/me/results/{self.attempt_id}",
            headers=self.auth(self.student_token),
        ).json()
        self.assertEqual(detail["awarded_marks"], 4)
        self.assertEqual(detail["max_marks"], 5)

    def test_student_other_result_not_visible(self):
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/finalize",
            headers=self.auth(self.admin_token),
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/publish",
            headers=self.auth(self.admin_token),
        )
        response = asgi_request(
            self.app,
            "GET",
            f"/api/v1/me/results/{self.attempt_id}",
            headers=self.auth(self.other_token),
        )
        self.assertEqual(response.status_code, 404)

    def test_publish_requires_finalized(self):
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/publish",
            headers=self.auth(self.admin_token),
        )
        # Not finalized yet? Actually we finalized? In this test no finalize.
        self.assertIn(response.status_code, (404, 409))

    def test_correction_marks_review(self):
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/finalize",
            headers=self.auth(self.admin_token),
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/publish",
            headers=self.auth(self.admin_token),
        )
        # Change grade after publication.
        asgi_request(
            self.app,
            "PUT",
            f"/api/v1/exam-attempts/{self.attempt_id}/manual-grading/questions/{self.question_id}",
            headers=self.auth(self.admin_token),
            json_body={"awarded_marks": 5, "feedback": "Updated"},
        )
        result = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exam-attempts/{self.attempt_id}/result",
            headers=self.auth(self.admin_token),
        ).json()
        self.assertTrue(result["needs_review"])

    def test_admin_authorization(self):
        response = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/finalize",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_student_response_hides_answers_and_audit(self):
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/finalize",
            headers=self.auth(self.admin_token),
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/publish",
            headers=self.auth(self.admin_token),
        )
        detail = asgi_request(
            self.app,
            "GET",
            f"/api/v1/me/results/{self.attempt_id}",
            headers=self.auth(self.student_token),
        ).json()
        self.assertEqual(
            set(detail),
            {
                "attempt_id",
                "exam_title",
                "awarded_marks",
                "max_marks",
                "percentage",
                "published_at",
            },
        )

    def test_correction_after_publication_hides_result_until_republish(self):
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/finalize",
            headers=self.auth(self.admin_token),
        )
        asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/publish",
            headers=self.auth(self.admin_token),
        )
        asgi_request(
            self.app,
            "PUT",
            f"/api/v1/exam-attempts/{self.attempt_id}/manual-grading/questions/{self.question_id}",
            headers=self.auth(self.admin_token),
            json_body={"awarded_marks": 5, "feedback": "Corrected"},
        )
        # Published values are unchanged until an administrator re-finalizes.
        before = asgi_request(
            self.app,
            "GET",
            f"/api/v1/me/results/{self.attempt_id}",
            headers=self.auth(self.student_token),
        ).json()
        self.assertEqual(before["awarded_marks"], 4)

        recalculated = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/finalize",
            headers=self.auth(self.admin_token),
        ).json()
        self.assertEqual(recalculated["status"], "finalized")
        self.assertEqual(recalculated["awarded_marks"], 5)
        hidden = asgi_request(
            self.app,
            "GET",
            f"/api/v1/me/results/{self.attempt_id}",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(hidden.status_code, 404)

        republished = asgi_request(
            self.app,
            "POST",
            f"/api/v1/exam-attempts/{self.attempt_id}/publish",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(republished.status_code, 200)
        after = asgi_request(
            self.app,
            "GET",
            f"/api/v1/me/results/{self.attempt_id}",
            headers=self.auth(self.student_token),
        ).json()
        self.assertEqual(after["awarded_marks"], 5)
        publications = asgi_request(
            self.app,
            "GET",
            f"/api/v1/exam-attempts/{self.attempt_id}/publications",
            headers=self.auth(self.admin_token),
        ).json()
        self.assertEqual(len(publications), 2)


class ResultConcurrencyTests(unittest.TestCase):
    """Service-level concurrency tests on a shared SQLite file database."""

    def setUp(self):
        from api.models.exam_attempt import ExamAttempt
        from api.models.exam_grading import ExamQuestionGrade
        from api.models.exam_question import ExamQuestion
        from api.models.exam_session import ExamSession
        from api.models.participant import Participant
        from api.models.exam import Exam

        fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.engine = create_engine(
            f"sqlite:///{self.db_path}",
            connect_args={"check_same_thread": False, "timeout": 30},
        )

        @sa_event.listens_for(self.engine, "connect")
        def _fk(dbapi_connection, _record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.admin_id = str(uuid.uuid4())
        self.student_id = str(uuid.uuid4())
        self.attempt_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)

        with self.Session() as session:
            session.add_all(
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
                        id=self.student_id,
                        email="student@example.com",
                        full_name="Student",
                        password_hash=hash_password("password123"),
                        role="student",
                        status="active",
                    ),
                ]
            )
            session.flush()
            exam = Exam(
                title="Concurrency Exam",
                duration_minutes=30,
                status="published",
                created_by=self.admin_id,
            )
            session.add(exam)
            session.flush()
            question = ExamQuestion(
                exam_id=exam.id,
                question_type="long_answer",
                prompt="Explain.",
                marks=5,
                position=1,
                is_required=True,
            )
            session.add(question)
            session.flush()
            exam_session = ExamSession(
                exam_id=exam.id,
                scheduled_start=now - timedelta(hours=1),
                scheduled_end=now + timedelta(hours=1),
                status="running",
                started_at=now - timedelta(hours=1),
            )
            session.add(exam_session)
            session.flush()
            participant = Participant(
                exam_session_id=exam_session.id,
                student_id=self.student_id,
                join_status="joined",
            )
            session.add(participant)
            session.flush()
            session.add(
                ExamAttempt(
                    id=self.attempt_id,
                    exam_session_id=exam_session.id,
                    participant_id=participant.id,
                    status="submitted",
                    started_at=now - timedelta(minutes=30),
                    deadline=now + timedelta(minutes=30),
                    submitted_at=now - timedelta(minutes=5),
                )
            )
            session.flush()
            session.add(
                ExamQuestionGrade(
                    attempt_id=self.attempt_id,
                    question_id=question.id,
                    awarded_marks=4,
                    max_marks=5,
                    grading_status="graded",
                    grading_method="manual",
                    grader_id=self.admin_id,
                    graded_at=now,
                )
            )
            session.commit()

    def tearDown(self):
        self.engine.dispose()
        try:
            os.remove(self.db_path)
        except OSError:
            pass

    def _run_concurrently(self, action):
        from api.services.result_service import ResultService

        barrier = threading.Barrier(2)
        errors = []

        def worker():
            session = self.Session()
            try:
                barrier.wait(timeout=5)
                action(ResultService(), session)
                session.commit()
            except Exception as exc:  # pragma: no cover - test signal
                session.rollback()
                errors.append(exc)
            finally:
                session.close()

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        return errors

    def test_concurrent_finalize_creates_one_result(self):
        from api.models.exam_result import ExamResult

        errors = self._run_concurrently(
            lambda service, session: service.finalize(
                session, self.attempt_id, self.admin_id
            )
        )
        self.assertEqual(errors, [])
        with self.Session() as session:
            results = session.scalars(select(ExamResult)).all()
            self.assertEqual(len(results), 1)
            self.assertEqual(results[0].awarded_marks, 4)
            self.assertEqual(results[0].percentage, 80)

    def test_concurrent_publish_creates_one_publication(self):
        from api.models.exam_result import ExamResultPublication
        from api.services.result_service import ResultService

        with self.Session() as session:
            ResultService().finalize(
                session, self.attempt_id, self.admin_id
            )
            session.commit()
        errors = self._run_concurrently(
            lambda service, session: service.publish(
                session, self.attempt_id, self.admin_id
            )
        )
        self.assertEqual(errors, [])
        with self.Session() as session:
            publications = session.scalars(
                select(ExamResultPublication)
            ).all()
            self.assertEqual(len(publications), 1)


if __name__ == "__main__":
    unittest.main()