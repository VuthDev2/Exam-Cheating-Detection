"""Opt-in PostgreSQL transaction integrity tests.

These tests run only when POSTGRES_TEST_DATABASE_URL is configured,
validated, and ALLOW_DESTRUCTIVE_POSTGRES_TESTS is enabled. They never
use DATABASE_URL.
"""

import threading
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as OrmSession

from api.models import (
    Base,
    Exam,
    ExamSession,
    MonitoringSession,
    Participant,
    User,
)
from api.services.monitoring_session_service import (
    ConflictError,
    MonitoringSessionService,
)

from tests.postgres_test_support import (
    apply_postgres_migrations,
    make_postgres_engine,
    make_postgres_session_factory,
    postgres_test_status,
    validate_postgres_test_url,
)

READY, REASON, TEST_URL = postgres_test_status()


@unittest.skipUnless(READY, REASON)
class PostgresTransactionIntegrityTests(unittest.TestCase):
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
        self.user_ids = []
        self.exam_ids = []
        self.exam_session_ids = []
        self.participant_ids = []

    def tearDown(self):
        session = self.Session()
        try:
            if self.participant_ids:
                session.query(MonitoringSession).filter(
                    MonitoringSession.participant_id.in_(
                        self.participant_ids
                    )
                ).delete(synchronize_session=False)
                session.query(Participant).filter(
                    Participant.id.in_(self.participant_ids)
                ).delete(synchronize_session=False)
            if self.exam_session_ids:
                session.query(ExamSession).filter(
                    ExamSession.id.in_(self.exam_session_ids)
                ).delete(synchronize_session=False)
            if self.exam_ids:
                session.query(Exam).filter(
                    Exam.id.in_(self.exam_ids)
                ).delete(synchronize_session=False)
            if self.user_ids:
                session.query(User).filter(
                    User.id.in_(self.user_ids)
                ).delete(synchronize_session=False)
            session.commit()
        except Exception:
            session.rollback()
        finally:
            session.close()

    def _create_prereqs(self, session, *, join_status="joined"):
        student_id = str(uuid.uuid4())
        supervisor_id = str(uuid.uuid4())
        student = User(
            id=student_id,
            email=f"{student_id}@example.com",
            full_name="Student",
            password_hash="hash",
            role="student",
            status="active",
        )
        supervisor = User(
            id=supervisor_id,
            email=f"{supervisor_id}@example.com",
            full_name="Supervisor",
            password_hash="hash",
            role="supervisor",
            status="active",
        )
        session.add_all([student, supervisor])
        session.flush()

        exam = Exam(
            title="Exam",
            duration_minutes=60,
            created_by=supervisor_id,
        )
        session.add(exam)
        session.flush()

        now = datetime.now(timezone.utc)
        exam_session = ExamSession(
            exam_id=exam.id,
            scheduled_start=now - timedelta(minutes=5),
            scheduled_end=now + timedelta(hours=1),
            status="running",
        )
        session.add(exam_session)
        session.flush()

        participant = Participant(
            exam_session_id=exam_session.id,
            student_id=student_id,
            join_status=join_status,
            joined_at=now if join_status == "joined" else None,
        )
        session.add(participant)
        session.flush()
        session.commit()

        self.user_ids.extend([student_id, supervisor_id])
        self.exam_ids.append(exam.id)
        self.exam_session_ids.append(exam_session.id)
        self.participant_ids.append(participant.id)

        return {
            "student_id": student_id,
            "supervisor_id": supervisor_id,
            "exam_id": exam.id,
            "exam_session_id": exam_session.id,
            "participant_id": participant.id,
        }

    def test_nested_savepoint_conflict_preserves_outer_transaction(self):
        from sqlalchemy import event as sa_event

        setup_session = self.Session()
        data = self._create_prereqs(setup_session)
        setup_session.close()

        service = MonitoringSessionService()
        first_created = threading.Event()
        second_insert_started = threading.Event()
        errors = []
        second_tid = [None]

        def before_cursor(conn, cursor, statement, parameters,
                          context, executemany):
            if (
                second_tid[0] is not None
                and threading.get_ident() == second_tid[0]
                and statement.lstrip().upper().startswith("INSERT")
                and "monitoring_sessions" in statement.lower()
            ):
                second_insert_started.set()

        sa_event.listen(
            self.engine, "before_cursor_execute", before_cursor
        )

        def first_writer():
            session = self.Session()
            try:
                monitoring_session = service.create(
                    session,
                    participant_id=data["participant_id"],
                )
                session.flush()
                first_created.set()
                second_insert_started.wait(timeout=5)
                session.commit()
            except Exception as exc:  # pragma: no cover - failure path
                errors.append(exc)
                session.rollback()
            finally:
                session.close()

        def second_writer():
            second_tid[0] = threading.get_ident()
            session = self.Session()
            try:
                first_created.wait(timeout=5)
                user = session.get(User, data["student_id"])
                user.full_name = "Pending After Conflict"
                with self.assertRaises(ConflictError):
                    service.create(
                        session,
                        participant_id=data["participant_id"],
                    )
                session.commit()

                verify = self.Session()
                try:
                    reloaded = verify.get(User, data["student_id"])
                    self.assertEqual(
                        reloaded.full_name, "Pending After Conflict"
                    )
                    count = verify.query(MonitoringSession).filter_by(
                        participant_id=data["participant_id"]
                    ).count()
                    self.assertEqual(count, 1)
                finally:
                    verify.close()
            except Exception as exc:  # pragma: no cover - failure path
                errors.append(exc)
                session.rollback()
            finally:
                session.close()

        try:
            first_thread = threading.Thread(target=first_writer)
            second_thread = threading.Thread(target=second_writer)
            first_thread.start()
            second_thread.start()
            first_thread.join(timeout=10)
            second_thread.join(timeout=10)

            self.assertFalse(first_thread.is_alive())
            self.assertFalse(second_thread.is_alive())
            self.assertFalse(errors)
        finally:
            sa_event.remove(
                self.engine, "before_cursor_execute", before_cursor
            )

    def test_unrelated_pending_change_survives_conflict(self):
        setup_session = self.Session()
        data = self._create_prereqs(setup_session)
        existing = MonitoringSessionService().create(
            setup_session, participant_id=data["participant_id"]
        )
        setup_session.commit()
        setup_session.close()

        session = self.Session()
        try:
            user = session.get(User, data["student_id"])
            user.full_name = "Preserved By Conflict"
            with self.assertRaises(ConflictError):
                MonitoringSessionService().create(
                    session, participant_id=data["participant_id"]
                )
            session.commit()

            verify = self.Session()
            try:
                reloaded = verify.get(User, data["student_id"])
                self.assertEqual(
                    reloaded.full_name, "Preserved By Conflict"
                )
                count = verify.query(MonitoringSession).filter_by(
                    participant_id=data["participant_id"]
                ).count()
                self.assertEqual(count, 1)
            finally:
                verify.close()
        finally:
            session.close()

    def test_concurrent_creation_returns_one_session(self):
        setup_session = self.Session()
        data = self._create_prereqs(setup_session)
        setup_session.close()

        service = MonitoringSessionService()
        thread_count = 5
        barrier = threading.Barrier(thread_count)
        results = []
        result_lock = threading.Lock()

        def worker():
            session = self.Session()
            try:
                barrier.wait(timeout=5)
                monitoring_session, created = service.get_or_create(
                    session, participant_id=data["participant_id"]
                )
                session.commit()
                with result_lock:
                    results.append((monitoring_session.id, created))
            except Exception as exc:
                session.rollback()
                with result_lock:
                    results.append(exc)
            finally:
                session.close()

        threads = [
            threading.Thread(target=worker)
            for _ in range(thread_count)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        exceptions = [r for r in results if isinstance(r, Exception)]
        self.assertEqual(exceptions, [])
        self.assertEqual(len(results), thread_count)

        ids = [r[0] for r in results if isinstance(r, tuple)]
        created_flags = [r[1] for r in results if isinstance(r, tuple)]
        self.assertEqual(len(set(ids)), 1)
        self.assertEqual(sum(1 for flag in created_flags if flag), 1)

        verify = self.Session()
        try:
            count = verify.query(MonitoringSession).filter_by(
                participant_id=data["participant_id"]
            ).count()
            self.assertEqual(count, 1)
        finally:
            verify.close()

    def test_participant_unique_constraint(self):
        setup_session = self.Session()
        data = self._create_prereqs(setup_session)
        setup_session.close()

        session = self.Session()
        try:
            duplicate = Participant(
                exam_session_id=data["exam_session_id"],
                student_id=data["student_id"],
                join_status="invited",
            )
            session.add(duplicate)
            with self.assertRaises(IntegrityError):
                session.flush()
            session.rollback()
        finally:
            session.close()

    def test_monitoring_session_unique_constraint(self):
        setup_session = self.Session()
        data = self._create_prereqs(setup_session)
        existing = MonitoringSessionService().create(
            setup_session, participant_id=data["participant_id"]
        )
        setup_session.commit()
        setup_session.close()

        session = self.Session()
        try:
            duplicate = MonitoringSession(
                participant_id=data["participant_id"]
            )
            session.add(duplicate)
            with self.assertRaises(IntegrityError):
                session.flush()
            session.rollback()
        finally:
            session.close()


if __name__ == "__main__":
    unittest.main()