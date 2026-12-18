"""Opt-in PostgreSQL worker-status integrity tests.

These tests run only when POSTGRES_TEST_DATABASE_URL is configured,
validated, and ALLOW_DESTRUCTIVE_POSTGRES_TESTS is enabled.
"""

import threading
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from api.models import (
    Base,
    Exam,
    ExamSession,
    MonitoringSession,
    Participant,
    User,
)
from api.services.monitoring_session_service import (
    MonitoringSessionService,
)
from api.services.monitoring_session_status_service import (
    StatusUpdateResult,
    update_monitoring_session_status,
)
from api.worker_registry import WorkerRegistry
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
class PostgresWorkerStatusTests(unittest.TestCase):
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
        self._orig_engine = dependencies._engine
        self._orig_factory = dependencies._session_factory
        dependencies._engine = None
        dependencies._session_factory = self.Session

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory

        session = self.Session()
        try:
            if self.monitoring_session_ids:
                session.query(MonitoringSession).filter(
                    MonitoringSession.id.in_(
                        self.monitoring_session_ids
                    )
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

    def _create_monitoring_session(self):
        service = MonitoringSessionService()
        session = self.Session()
        creator_id = str(uuid.uuid4())
        student_id = str(uuid.uuid4())
        session.add(
            User(
                id=creator_id,
                email=f"{creator_id}@example.com",
                full_name="Creator",
                password_hash="hash",
                role="supervisor",
                status="active",
            )
        )
        session.add(
            User(
                id=student_id,
                email=f"{student_id}@example.com",
                full_name="Student",
                password_hash="hash",
                role="student",
                status="active",
            )
        )
        session.flush()

        exam = Exam(
            title="Exam",
            duration_minutes=30,
            created_by=creator_id,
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

        monitoring_session = service.get_or_create(
            session, participant_id=participant.id
        )[0]
        session.commit()

        self.user_ids.extend([creator_id, student_id])
        self.exam_ids.append(exam.id)
        self.exam_session_ids.append(exam_session.id)
        self.participant_ids.append(participant.id)
        self.monitoring_session_ids.append(monitoring_session.id)
        session.close()
        return monitoring_session.id

    def _bind_worker(self, monitoring_session_id):
        session = self.Session()
        ms = session.get(MonitoringSession, monitoring_session_id)
        worker_id = str(uuid.uuid4())
        service = MonitoringSessionService()
        generation = service.bind_worker(
            session, ms, worker_instance_id=worker_id
        )
        session.commit()
        session.close()
        return worker_id, generation

    def test_conditional_status_update_persists(self):
        ms_id = self._create_monitoring_session()
        worker_id, generation = self._bind_worker(ms_id)

        result = update_monitoring_session_status(
            self.Session,
            monitoring_session_id=ms_id,
            worker_instance_id=worker_id,
            worker_generation=generation,
            expected_statuses=("connecting",),
            new_status="calibrating",
        )
        self.assertEqual(result, StatusUpdateResult.SUCCESS)

        session = self.Session()
        ms = session.get(MonitoringSession, ms_id)
        self.assertEqual(ms.status, "calibrating")
        session.close()

    def test_stale_worker_generation_is_rejected(self):
        ms_id = self._create_monitoring_session()
        worker_id, generation = self._bind_worker(ms_id)

        result = update_monitoring_session_status(
            self.Session,
            monitoring_session_id=ms_id,
            worker_instance_id=worker_id,
            worker_generation=generation + 1,
            expected_statuses=("connecting",),
            new_status="calibrating",
        )
        self.assertEqual(result, StatusUpdateResult.STALE)

        session = self.Session()
        ms = session.get(MonitoringSession, ms_id)
        self.assertEqual(ms.status, "connecting")
        session.close()

    def test_unexpected_worker_failure_persists_failed(self):
        ms_id = self._create_monitoring_session()
        worker_id, generation = self._bind_worker(ms_id)

        registry = WorkerRegistry()

        def handler(report):
            return update_monitoring_session_status(
                self.Session,
                monitoring_session_id=report["monitoring_session_id"],
                worker_instance_id=report["worker_instance_id"],
                worker_generation=report["worker_generation"],
                expected_statuses=(
                    "connecting",
                    "calibrating",
                    "monitoring",
                    "failed",
                ),
                new_status="failed",
            )

        registry.set_failure_handler(handler)
        registry.report_worker_failure(ms_id, worker_id, generation)
        registry.wait_for_failure_processing(timeout=2.0)

        session = self.Session()
        ms = session.get(MonitoringSession, ms_id)
        self.assertEqual(ms.status, "failed")
        session.close()
        self.assertEqual(registry.failed_failure_report_count, 0)

    def test_failure_report_retry_and_consistency(self):
        ms_id = self._create_monitoring_session()
        worker_id, generation = self._bind_worker(ms_id)

        attempts = {"n": 0}

        def failing_handler(report):
            attempts["n"] += 1
            raise RuntimeError("permanent")

        registry = WorkerRegistry()
        registry.set_failure_handler(failing_handler)
        registry.report_worker_failure(ms_id, worker_id, generation)
        registry.wait_for_failure_processing(timeout=2.0)

        self.assertGreaterEqual(attempts["n"], 2)
        self.assertGreaterEqual(
            registry.failed_failure_report_count, 1
        )

        def succeeding_handler(report):
            return update_monitoring_session_status(
                self.Session,
                monitoring_session_id=report["monitoring_session_id"],
                worker_instance_id=report["worker_instance_id"],
                worker_generation=report["worker_generation"],
                expected_statuses=(
                    "connecting",
                    "calibrating",
                    "monitoring",
                    "failed",
                ),
                new_status="failed",
            )

        registry.set_failure_handler(succeeding_handler)
        retried = registry.retry_failed_reports()
        self.assertGreaterEqual(retried, 1)
        registry.wait_for_failure_processing(timeout=2.0)

        self.assertEqual(
            registry.failed_failure_report_count, 0
        )
        session = self.Session()
        ms = session.get(MonitoringSession, ms_id)
        self.assertEqual(ms.status, "failed")
        session.close()

    def test_status_update_rollback_on_persistence_failure(self):
        ms_id = self._create_monitoring_session()
        worker_id, generation = self._bind_worker(ms_id)

        class FailingFactory:
            def __call__(self):
                session = self.outer()
                original_commit = session.commit

                def failing_commit():
                    raise RuntimeError("boom")

                session.commit = failing_commit
                return session

            def outer(self):
                return self.session_factory()

        factory = FailingFactory()
        factory.session_factory = self.Session

        result = update_monitoring_session_status(
            factory,
            monitoring_session_id=ms_id,
            worker_instance_id=worker_id,
            worker_generation=generation,
            expected_statuses=("connecting",),
            new_status="calibrating",
            max_attempts=1,
            retry_delays=(0.0,),
        )
        self.assertEqual(result, StatusUpdateResult.FAILED)

        session = self.Session()
        ms = session.get(MonitoringSession, ms_id)
        self.assertEqual(ms.status, "connecting")
        session.close()

    def test_invalid_transition_does_not_change_status(self):
        ms_id = self._create_monitoring_session()
        worker_id, generation = self._bind_worker(ms_id)

        result = update_monitoring_session_status(
            self.Session,
            monitoring_session_id=ms_id,
            worker_instance_id=worker_id,
            worker_generation=generation,
            expected_statuses=("monitoring",),
            new_status="failed",
        )
        self.assertEqual(
            result, StatusUpdateResult.INVALID_TRANSITION
        )

        session = self.Session()
        ms = session.get(MonitoringSession, ms_id)
        self.assertEqual(ms.status, "connecting")
        session.close()


if __name__ == "__main__":
    unittest.main()
