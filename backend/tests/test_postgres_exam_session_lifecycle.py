"""Opt-in PostgreSQL exam-session lifecycle concurrency tests.

These tests run only when POSTGRES_TEST_DATABASE_URL is configured,
validated, and ALLOW_DESTRUCTIVE_POSTGRES_TESTS is enabled.
"""

import threading
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from api.models import Base, Exam, ExamSession, Participant, User
from api.models.exam_attempt import ExamAttempt
from api.models.exam_question import ExamQuestion
from api.models.monitoring_notice_acknowledgement import (
    MonitoringNoticeAcknowledgement,
)
from api.models.monitoring_session import MonitoringSession
from api.services.exam_answer_service import (
    AttemptNotActiveError as AnswerAttemptNotActiveError,
    ExamAnswerService,
)
from api.services.exam_attempt_service import ExamAttemptService
from api.services.exam_service import ExamService, InvalidStatusTransitionError
from api.services.participant_service import ParticipantService

from tests.postgres_test_support import (
    apply_postgres_migrations,
    make_postgres_engine,
    make_postgres_session_factory,
    postgres_test_status,
    validate_postgres_test_url,
)

import api.dependencies as dependencies
import api.models  # noqa: F401

READY, REASON, TEST_URL = postgres_test_status()


@unittest.skipUnless(READY, REASON)
class PostgresExamSessionLifecycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.database_url = validate_postgres_test_url(TEST_URL)
        apply_postgres_migrations(cls.database_url)
        cls.engine = make_postgres_engine(cls.database_url)
        cls.Session = make_postgres_session_factory(cls.engine)

    @classmethod
    def tearDownClass(cls):
        engine = getattr(cls, "engine", None)
        if engine is not None:
            engine.dispose()

    def setUp(self):
        self.ids = {
            "users": [],
            "exams": [],
            "sessions": [],
            "participants": [],
        }
        self._orig_engine = dependencies._engine
        self._orig_factory = dependencies._session_factory
        dependencies._engine = None
        dependencies._session_factory = self.Session

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        session = self.Session()
        try:
            if self.ids["participants"]:
                session.query(Participant).filter(
                    Participant.id.in_(self.ids["participants"])
                ).delete(synchronize_session=False)
            if self.ids["sessions"]:
                session.query(ExamSession).filter(
                    ExamSession.id.in_(self.ids["sessions"])
                ).delete(synchronize_session=False)
            if self.ids["exams"]:
                session.query(Exam).filter(
                    Exam.id.in_(self.ids["exams"])
                ).delete(synchronize_session=False)
            if self.ids["users"]:
                session.query(User).filter(
                    User.id.in_(self.ids["users"])
                ).delete(synchronize_session=False)
            session.commit()
        except Exception:
            session.rollback()
        finally:
            session.close()

    def _seed_session(self, status="scheduled"):
        session = self.Session()
        admin_id = str(uuid.uuid4())
        student_id = str(uuid.uuid4())
        session.add_all([
            User(id=admin_id, email=f"{admin_id}@example.com",
                 full_name="Admin", password_hash="x",
                 role="administrator", status="active"),
            User(id=student_id, email=f"{student_id}@example.com",
                 full_name="Student", password_hash="x",
                 role="student", status="active"),
        ])
        session.flush()
        exam = Exam(title="Exam", duration_minutes=30,
                    status="published", created_by=admin_id)
        session.add(exam)
        session.flush()
        now = datetime.now(timezone.utc)
        exam_session = ExamSession(
            exam_id=exam.id,
            scheduled_start=now - timedelta(minutes=5),
            scheduled_end=now + timedelta(hours=1),
            status=status,
        )
        session.add(exam_session)
        session.flush()
        participant = Participant(
            exam_session_id=exam_session.id,
            student_id=student_id,
            join_status="invited",
        )
        session.add(participant)
        session.flush()
        session.commit()
        self.ids["users"].extend([admin_id, student_id])
        self.ids["exams"].append(exam.id)
        self.ids["sessions"].append(exam_session.id)
        self.ids["participants"].append(participant.id)
        session.close()
        return exam_session.id, participant.id

    def test_concurrent_start_requests(self):
        session_id, _ = self._seed_session("scheduled")
        results = []

        def worker():
            db = self.Session()
            try:
                es = ExamService().get_exam_session(db, session_id)
                try:
                    updated, transitioned = ExamService().start_exam_session(
                        db, es
                    )
                    db.commit()
                    results.append((updated.status, transitioned))
                except Exception as exc:
                    db.rollback()
                    results.append(("error", str(exc)))
            finally:
                db.close()

        threads = [threading.Thread(target=worker) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        statuses = {r[0] for r in results}
        self.assertEqual(statuses, {"running"})
        db = self.Session()
        final = db.get(ExamSession, session_id)
        self.assertEqual(final.status, "running")
        self.assertIsNotNone(final.started_at)
        db.close()

    def test_concurrent_finish_and_cancel(self):
        session_id, _ = self._seed_session("running")
        results = []

        def finish_worker():
            db = self.Session()
            try:
                es = ExamService().get_exam_session(db, session_id)
                try:
                    updated, transitioned = ExamService().finish_exam_session(
                        db, es
                    )
                    db.commit()
                    results.append(("finish", updated.status, transitioned))
                except Exception as exc:
                    db.rollback()
                    results.append(("finish", "error", str(exc)))
            finally:
                db.close()

        def cancel_worker():
            db = self.Session()
            try:
                es = ExamService().get_exam_session(db, session_id)
                try:
                    updated, transitioned = ExamService().cancel_exam_session(
                        db, es
                    )
                    db.commit()
                    results.append(("cancel", updated.status, transitioned))
                except Exception as exc:
                    db.rollback()
                    results.append(("cancel", "error", str(exc)))
            finally:
                db.close()

        t1 = threading.Thread(target=finish_worker)
        t2 = threading.Thread(target=cancel_worker)
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        db = self.Session()
        final = db.get(ExamSession, session_id)
        self.assertIn(final.status, ("finished", "cancelled"))
        db.close()

    def test_duplicate_join_idempotent(self):
        session_id, participant_id = self._seed_session("running")
        db = self.Session()
        p = db.get(Participant, participant_id)
        # ensure running window
        svc = ParticipantService()
        first = svc.join(db, participant=p)
        db.commit()
        joined_at = first.joined_at
        second = svc.join(db, participant=first)
        db.commit()
        self.assertEqual(second.join_status, "joined")
        self.assertEqual(second.joined_at, joined_at)
        db.close()

    def test_submit_idempotent(self):
        session_id, participant_id = self._seed_session("running")
        db = self.Session()
        p = db.get(Participant, participant_id)
        svc = ParticipantService()
        svc.join(db, participant=p)
        db.commit()
        p = db.get(Participant, participant_id)
        first = svc.submit(db, participant=p)
        db.commit()
        submitted_at = first.submitted_at
        p = db.get(Participant, participant_id)
        second = svc.submit(db, participant=p)
        db.commit()
        self.assertEqual(second.join_status, "submitted")
        self.assertEqual(second.submitted_at, submitted_at)
        db.close()

    def _seed_attempt_ready(self):
        """Seed a running session with a joined, monitored student and attempt."""
        session_id, participant_id = self._seed_session("running")
        db = self.Session()
        try:
            participant = db.get(Participant, participant_id)
            now = datetime.now(timezone.utc)
            participant.join_status = "joined"
            participant.joined_at = now
            exam_session = db.get(ExamSession, session_id)
            exam = db.get(Exam, exam_session.exam_id)
            question = ExamQuestion(
                exam_id=exam.id,
                question_type="short_answer",
                prompt="Answer",
                marks=1,
                position=1,
                is_required=True,
            )
            db.add(question)
            db.flush()
            db.add(
                MonitoringNoticeAcknowledgement(
                    student_id=participant.student_id,
                    exam_session_id=session_id,
                    notice_version="1",
                    acknowledged_at=now,
                )
            )
            db.add(
                MonitoringSession(
                    participant_id=participant.id,
                    status="monitoring",
                    calibration_status="calibrated",
                    started_at=now,
                )
            )
            attempt = ExamAttempt(
                exam_session_id=session_id,
                participant_id=participant.id,
                status="in_progress",
                started_at=now,
                deadline=now + timedelta(hours=1),
            )
            db.add(attempt)
            db.flush()
            attempt_id = attempt.id
            question_id = question.id
            student_id = participant.student_id
            db.commit()
            return session_id, participant_id, student_id, attempt_id, question_id
        finally:
            db.close()

    def test_concurrent_submission_routes_produce_one_terminal_state(self):
        (
            session_id,
            participant_id,
            student_id,
            attempt_id,
            _question_id,
        ) = self._seed_attempt_ready()
        results = []

        def worker(require_attempt):
            db = self.Session()
            try:
                participant, attempt = (
                    ExamAttemptService().submit_student_exam(
                        db,
                        session_id,
                        student_id,
                        require_attempt=require_attempt,
                    )
                )
                db.commit()
                results.append(("ok", attempt.status if attempt else None))
            except Exception as exc:
                db.rollback()
                results.append(("error", str(exc)))
            finally:
                db.close()

        threads = [
            threading.Thread(target=worker, args=(False,)),
            threading.Thread(target=worker, args=(True,)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual([r[0] for r in results], ["ok", "ok"])
        db = self.Session()
        attempt = db.get(ExamAttempt, attempt_id)
        participant = db.get(Participant, participant_id)
        self.assertEqual(attempt.status, "submitted")
        self.assertIsNotNone(attempt.submitted_at)
        self.assertEqual(participant.join_status, "submitted")
        self.assertIsNotNone(participant.submitted_at)
        db.close()

    def test_session_finish_and_answer_save_cannot_contradict_terminal_state(
        self,
    ):
        (
            session_id,
            _participant_id,
            student_id,
            attempt_id,
            question_id,
        ) = self._seed_attempt_ready()
        results = []

        def finish_worker():
            db = self.Session()
            try:
                es = ExamService().get_exam_session(db, session_id)
                updated, _changed = ExamService().finish_exam_session(db, es)
                db.commit()
                results.append(("finish", updated.status))
            except Exception as exc:
                db.rollback()
                results.append(("finish_error", str(exc)))
            finally:
                db.close()

        def save_worker():
            db = self.Session()
            try:
                ExamAnswerService().save_answer(
                    db,
                    session_id,
                    student_id,
                    question_id,
                    None,
                    "late answer",
                )
                db.commit()
                results.append(("save", "ok"))
            except AnswerAttemptNotActiveError:
                db.rollback()
                results.append(("save", "rejected"))
            except Exception as exc:
                db.rollback()
                results.append(("save_error", str(exc)))
            finally:
                db.close()

        t1 = threading.Thread(target=finish_worker)
        t2 = threading.Thread(target=save_worker)
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        self.assertIn(("finish", "finished"), results)
        self.assertIn(results[0][0], ("finish", "save"))
        self.assertTrue(
            any(r == ("save", "ok") or r == ("save", "rejected") for r in results)
        )
        db = self.Session()
        attempt = db.get(ExamAttempt, attempt_id)
        self.assertEqual(attempt.status, "expired")
        self.assertIsNone(attempt.submitted_at)
        db.close()
        # Any later answer write is rejected.
        db = self.Session()
        try:
            with self.assertRaises(AnswerAttemptNotActiveError):
                ExamAnswerService().save_answer(
                    db,
                    session_id,
                    student_id,
                    question_id,
                    None,
                    "after finish",
                )
        finally:
            db.rollback()
            db.close()


if __name__ == "__main__":
    unittest.main()
