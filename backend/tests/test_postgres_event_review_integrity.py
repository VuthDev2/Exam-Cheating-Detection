"""Opt-in PostgreSQL event and review integrity tests.

These tests run only when POSTGRES_TEST_DATABASE_URL is configured,
validated, and ALLOW_DESTRUCTIVE_POSTGRES_TESTS is enabled.
"""

import threading
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError

from api.models import (
    Exam,
    ExamSession,
    MonitoringEvent,
    MonitoringSession,
    Participant,
    SupervisorReview,
    User,
)
from api.services.monitoring_event_service import (
    MonitoringEventService,
    MonitoringSessionNotFoundError,
)
from api.services.monitoring_session_service import (
    MonitoringSessionService,
)
from api.services.supervisor_review_service import (
    SupervisorReviewService,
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
class PostgresEventReviewIntegrityTests(unittest.TestCase):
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
        self.monitoring_session_ids = []
        self.event_ids = []
        self.review_ids = []

    def tearDown(self):
        session = self.Session()
        try:
            if self.review_ids:
                session.query(SupervisorReview).filter(
                    SupervisorReview.id.in_(self.review_ids)
                ).delete(synchronize_session=False)
            if self.event_ids:
                session.query(MonitoringEvent).filter(
                    MonitoringEvent.id.in_(self.event_ids)
                ).delete(synchronize_session=False)
            if self.monitoring_session_ids:
                session.query(MonitoringSession).filter(
                    MonitoringSession.id.in_(self.monitoring_session_ids)
                ).delete(synchronize_session=False)
            if self.participant_ids:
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

    def _create_prereqs(self, session):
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
            join_status="joined",
            joined_at=now,
        )
        session.add(participant)
        session.flush()
        session.commit()

        monitoring_session = MonitoringSessionService().create(
            session, participant_id=participant.id
        )
        session.commit()

        self.user_ids.extend([student_id, supervisor_id])
        self.exam_ids.append(exam.id)
        self.exam_session_ids.append(exam_session.id)
        self.participant_ids.append(participant.id)
        self.monitoring_session_ids.append(monitoring_session.id)

        return {
            "student_id": student_id,
            "supervisor_id": supervisor_id,
            "exam_id": exam.id,
            "exam_session_id": exam_session.id,
            "participant_id": participant.id,
            "monitoring_session_id": monitoring_session.id,
        }

    def _make_event(self, session, monitoring_session_id, event_id=None):
        if event_id is None:
            event_id = str(uuid.uuid4())
        event_service = MonitoringEventService()
        events = event_service.create_events(
            session,
            monitoring_session_id,
            {
                "id": event_id,
                "event_type": "NO_FACE_DETECTED",
                "description": "No face detected.",
                "occurred_at": datetime.now(timezone.utc),
            },
        )
        session.commit()
        self.event_ids.append(event_id)
        return events[0]

    def test_duplicate_event_id_returns_existing_row(self):
        setup = self.Session()
        data = self._create_prereqs(setup)
        setup.close()

        event_id = str(uuid.uuid4())
        first_session = self.Session()
        first_event = self._make_event(
            first_session, data["monitoring_session_id"], event_id
        )
        first_session.close()

        second_session = self.Session()
        try:
            second_events = MonitoringEventService().create_events(
                second_session,
                data["monitoring_session_id"],
                {
                    "id": event_id,
                    "event_type": "NO_FACE_DETECTED",
                    "description": "Changed text.",
                    "occurred_at": datetime.now(timezone.utc),
                },
            )
            second_session.commit()
            self.assertEqual(len(second_events), 1)
            self.assertEqual(second_events[0].id, event_id)
            self.assertEqual(
                second_events[0].description, "No face detected."
            )

            count = second_session.query(MonitoringEvent).filter_by(
                id=event_id
            ).count()
            self.assertEqual(count, 1)
        finally:
            second_session.close()

    def test_concurrent_duplicate_event_writes(self):
        from sqlalchemy import event as sa_event

        setup = self.Session()
        data = self._create_prereqs(setup)
        setup.close()

        event_id = str(uuid.uuid4())
        service = MonitoringEventService()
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
                and "monitoring_events" in statement.lower()
            ):
                second_insert_started.set()

        sa_event.listen(
            self.engine, "before_cursor_execute", before_cursor
        )

        def first_writer():
            session = self.Session()
            try:
                events = service.create_events(
                    session,
                    data["monitoring_session_id"],
                    {
                        "id": event_id,
                        "event_type": "NO_FACE_DETECTED",
                        "description": "First write.",
                        "occurred_at": datetime.now(timezone.utc),
                    },
                )
                session.flush()
                first_created.set()
                # Wait until the second writer has reached its
                # INSERT, which blocks on the row lock held by
                # this uncommitted transaction. Then commit to
                # release the lock and force the conflict.
                second_insert_started.wait(timeout=5)
                session.commit()
                self.event_ids.append(events[0].id)
            except Exception as exc:
                errors.append(exc)
                session.rollback()
            finally:
                session.close()

        def second_writer():
            second_tid[0] = threading.get_ident()
            session = self.Session()
            try:
                first_created.wait(timeout=5)
                with self.assertRaises(IntegrityError):
                    service.create_events(
                        session,
                        data["monitoring_session_id"],
                        {
                            "id": event_id,
                            "event_type": "NO_FACE_DETECTED",
                            "description": "Second write.",
                            "occurred_at": datetime.now(timezone.utc),
                        },
                    )
                session.rollback()
            except Exception as exc:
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

        verify = self.Session()
        try:
            count = verify.query(MonitoringEvent).filter_by(
                id=event_id
            ).count()
            self.assertEqual(count, 1)
            stored = verify.get(MonitoringEvent, event_id)
            self.assertEqual(stored.description, "First write.")
        finally:
            verify.close()

    def test_different_event_ids_persist_independently(self):
        setup = self.Session()
        data = self._create_prereqs(setup)
        setup.close()

        first_id = str(uuid.uuid4())
        second_id = str(uuid.uuid4())

        session = self.Session()
        try:
            self._make_event(
                session, data["monitoring_session_id"], first_id
            )
            self._make_event(
                session, data["monitoring_session_id"], second_id
            )
            count = session.query(MonitoringEvent).filter(
                MonitoringEvent.monitoring_session_id
                == data["monitoring_session_id"]
            ).count()
            self.assertEqual(count, 2)
        finally:
            session.close()

    def test_valid_event_reference_review_persists(self):
        setup = self.Session()
        data = self._create_prereqs(setup)
        setup.close()

        event_id = str(uuid.uuid4())
        event_session = self.Session()
        self._make_event(
            event_session, data["monitoring_session_id"], event_id
        )
        event_session.close()

        review_service = SupervisorReviewService()
        review_session = self.Session()
        try:
            review = review_service.create(
                review_session,
                monitoring_session_id=data["monitoring_session_id"],
                reviewer_id=data["supervisor_id"],
                decision="no_issue",
                monitoring_event_id=event_id,
                notes="Valid review.",
            )
            review_session.commit()
            self.review_ids.append(review.id)

            stored = review_session.get(SupervisorReview, review.id)
            self.assertEqual(
                stored.monitoring_event_id, event_id
            )
        finally:
            review_session.close()

    def test_cross_session_event_reference_rejected_by_database(self):
        setup = self.Session()
        first_data = self._create_prereqs(setup)
        second_data = self._create_prereqs(setup)
        setup.close()

        event_id = str(uuid.uuid4())
        event_session = self.Session()
        self._make_event(
            event_session, first_data["monitoring_session_id"], event_id
        )
        event_session.close()

        session = self.Session()
        try:
            invalid_review = SupervisorReview(
                monitoring_session_id=second_data["monitoring_session_id"],
                monitoring_event_id=event_id,
                reviewer_id=second_data["supervisor_id"],
                decision="no_issue",
            )
            session.add(invalid_review)
            with self.assertRaises(IntegrityError):
                session.flush()
            session.rollback()
        finally:
            session.close()

    def test_session_only_review_persists(self):
        setup = self.Session()
        data = self._create_prereqs(setup)
        setup.close()

        review_service = SupervisorReviewService()
        session = self.Session()
        try:
            review = review_service.create(
                session,
                monitoring_session_id=data["monitoring_session_id"],
                reviewer_id=data["supervisor_id"],
                decision="needs_attention",
                notes="Session-level review.",
            )
            session.commit()
            self.review_ids.append(review.id)

            stored = session.get(SupervisorReview, review.id)
            self.assertIsNone(stored.monitoring_event_id)
        finally:
            session.close()

    def test_review_service_has_no_update_or_delete_methods(self):
        service = SupervisorReviewService()
        self.assertFalse(hasattr(service, "update"))
        self.assertFalse(hasattr(service, "delete"))
        self.assertFalse(hasattr(service, "update_review"))
        self.assertFalse(hasattr(service, "delete_review"))

    def test_missing_monitoring_session_event_raises_clear_error(self):
        setup = self.Session()
        data = self._create_prereqs(setup)
        setup.close()

        missing_session = str(uuid.uuid4())
        session = self.Session()
        try:
            with self.assertRaises(MonitoringSessionNotFoundError):
                MonitoringEventService().create_events(
                    session,
                    missing_session,
                    {
                        "event_type": "NO_FACE_DETECTED",
                        "description": "No session.",
                        "occurred_at": datetime.now(timezone.utc),
                    },
                )
            session.rollback()
        finally:
            session.close()


if __name__ == "__main__":
    unittest.main()