"""Phase 8.3-C2-V: worker failure callback verification tests."""

import threading
import time
import unittest
import uuid

from monitoring.event_record import StructuredEventRecord
from monitoring.session_event_worker import (
    SessionEventWorker,
    WorkerState,
    build_session_worker,
)

import api.dependencies as dependencies
from api.models import Base
from api.services.monitoring_session_status_service import (
    StatusUpdateResult,
    update_monitoring_session_status,
)
from api.worker_registry import WorkerRegistry
from sqlalchemy import create_engine, event as sa_event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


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


class FakeAdapter:
    def __init__(self, *, fail=False, permanent=False):
        self.fail = fail
        self.permanent = permanent
        self.calls = 0

    def persist(self, monitoring_session_id, records):
        self.calls += 1
        if self.fail:
            if self.permanent:
                raise ValueError("bad")
            raise RuntimeError("transient")
        return [record.id for record in records]


class WorkerFailureCallbackVerificationTests(unittest.TestCase):
    def test_unexpected_worker_exception_triggers_callback(self):
        called = []

        def cb(report):
            called.append(report)

        worker = build_session_worker(
            "session-unexpected", FakeAdapter(), failure_callback=cb
        )

        def boom():
            raise RuntimeError("unexpected boom")

        worker._run_delivery_loop = boom
        worker.start()
        deadline = time.monotonic() + 2.0
        while (
            worker._delivery_thread is not None
            and worker._delivery_thread.is_alive()
            and time.monotonic() < deadline
        ):
            time.sleep(0.05)
        self.assertFalse(worker._delivery_thread.is_alive())
        self.assertEqual(worker.state, WorkerState.FAILED)
        self.assertEqual(len(called), 1)
        self.assertEqual(called[0].get("category"), "unexpected_exit")

    def test_expected_stop_does_not_trigger_callback(self):
        called = []

        def cb(report):
            called.append(report)

        worker = build_session_worker(
            "session-stop", FakeAdapter(), failure_callback=cb
        )
        worker.start()
        time.sleep(0.1)
        worker.stop()
        self.assertEqual(called, [])

    def test_normal_completion_does_not_trigger_callback(self):
        called = []

        def cb(report):
            called.append(report)

        worker = build_session_worker(
            "session-normal", FakeAdapter(), failure_callback=cb
        )
        worker.start()
        time.sleep(0.1)
        worker.stop()
        self.assertEqual(called, [])
        self.assertIn(
            worker.state, (WorkerState.STOPPED, WorkerState.FAILED)
        )

    def test_event_delivery_failure_does_not_fail_persisted_session(self):
        called = []

        def cb(report):
            called.append(report)

        adapter = FakeAdapter(fail=True, permanent=True)
        worker = build_session_worker(
            "session-delivery", adapter, failure_callback=cb
        )
        worker.start()
        time.sleep(0.1)
        record = StructuredEventRecord(
            id=str(uuid.uuid4()),
            event_type="NO_FACE_DETECTED",
            description="test",
            confidence=0.5,
            face_count=1,
            occurred_at=__import__("datetime").datetime.now(
                __import__("datetime").timezone.utc
            ),
        )
        worker._queue.put(record)
        time.sleep(0.5)
        self.assertGreater(worker.dead_letter_failed_count, 0)
        self.assertEqual(called, [])
        self.assertTrue(worker._delivery_thread.is_alive())
        worker.stop()

    def test_duplicate_callback_processed_once(self):
        calls = []

        def handler(report):
            calls.append(report)

        registry = WorkerRegistry()
        registry.set_failure_handler(handler)
        first = registry.report_worker_failure("ms-dup", "inst", 1)
        second = registry.report_worker_failure("ms-dup", "inst", 1)
        self.assertTrue(first)
        self.assertFalse(second)
        registry.wait_for_failure_processing(timeout=2.0)
        self.assertEqual(len(calls), 1)

    def test_transient_failure_then_success_retries(self):
        attempts = {"n": 0}

        def handler(report):
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise RuntimeError("transient")

        registry = WorkerRegistry()
        registry.set_failure_handler(handler)
        registry.report_worker_failure("ms-transient", "inst", 1)
        self.assertTrue(
            registry.wait_for_failure_processing(timeout=2.0)
        )
        self.assertEqual(attempts["n"], 2)

    def test_permanent_failure_remains_observable(self):
        attempts = {"n": 0}

        def handler(report):
            attempts["n"] += 1
            raise RuntimeError("permanent")

        registry = WorkerRegistry()
        registry.set_failure_handler(handler)
        registry.report_worker_failure("ms-perm", "inst", 1)
        self.assertTrue(
            registry.wait_for_failure_processing(timeout=2.0)
        )
        self.assertEqual(attempts["n"], 3)
        self.assertGreaterEqual(
            registry.failed_failure_report_count, 1
        )

    def test_stale_generation_rejected(self):
        engine = make_engine()
        Session = sessionmaker(bind=engine, expire_on_commit=False)
        service = __import__(
            "api.services.monitoring_session_service",
            fromlist=["MonitoringSessionService"],
        ).MonitoringSessionService()
        session = Session()
        creator_id = str(uuid.uuid4())
        from api.models.user import User
        from api.security import hash_password

        session.add(
            User(
                id=creator_id,
                email=f"{creator_id}@example.com",
                full_name="Creator",
                password_hash=hash_password("password123"),
                role="supervisor",
                status="active",
            )
        )
        session.flush()
        from api.models.exam import Exam
        from api.models.exam_session import ExamSession
        from api.models.participant import Participant
        import datetime as _dt

        exam = Exam(title="Exam", duration_minutes=30, created_by=creator_id)
        session.add(exam)
        session.flush()
        exam_session = ExamSession(
            exam_id=exam.id,
            scheduled_start=_dt.datetime.now(_dt.timezone.utc),
            scheduled_end=_dt.datetime.now(_dt.timezone.utc)
            + _dt.timedelta(hours=1),
            status="running",
        )
        session.add(exam_session)
        session.flush()
        student_id = str(uuid.uuid4())
        student = User(
            id=student_id,
            email=f"{student_id}@example.com",
            full_name="Student",
            password_hash=hash_password("password123"),
            role="student",
            status="active",
        )
        participant = Participant(
            exam_session_id=exam_session.id,
            student_id=student_id,
            join_status="joined",
        )
        session.add(student)
        session.add(participant)
        session.flush()
        monitoring_session, _ = service.get_or_create(
            session, participant_id=participant.id
        )
        session.commit()
        ms_id = monitoring_session.id

        worker_id = str(uuid.uuid4())
        generation = service.bind_worker(
            session, monitoring_session, worker_instance_id=worker_id
        )
        session.commit()
        session.close()

        result = update_monitoring_session_status(
            Session,
            monitoring_session_id=ms_id,
            worker_instance_id=worker_id,
            worker_generation=generation + 1,
            expected_statuses=("connecting",),
            new_status="calibrating",
        )
        self.assertEqual(result, StatusUpdateResult.STALE)
        engine.dispose()

    def test_terminal_status_preserved(self):
        engine = make_engine()
        Session = sessionmaker(bind=engine, expire_on_commit=False)
        service = __import__(
            "api.services.monitoring_session_service",
            fromlist=["MonitoringSessionService"],
        ).MonitoringSessionService()
        session = Session()
        creator_id = str(uuid.uuid4())
        from api.models.user import User
        from api.security import hash_password

        session.add(
            User(
                id=creator_id,
                email=f"{creator_id}@example.com",
                full_name="Creator",
                password_hash=hash_password("password123"),
                role="supervisor",
                status="active",
            )
        )
        session.flush()
        from api.models.exam import Exam
        from api.models.exam_session import ExamSession
        from api.models.participant import Participant
        import datetime as _dt

        exam = Exam(title="Exam", duration_minutes=30, created_by=creator_id)
        session.add(exam)
        session.flush()
        exam_session = ExamSession(
            exam_id=exam.id,
            scheduled_start=_dt.datetime.now(_dt.timezone.utc),
            scheduled_end=_dt.datetime.now(_dt.timezone.utc)
            + _dt.timedelta(hours=1),
            status="running",
        )
        session.add(exam_session)
        session.flush()
        student_id = str(uuid.uuid4())
        student = User(
            id=student_id,
            email=f"{student_id}@example.com",
            full_name="Student",
            password_hash=hash_password("password123"),
            role="student",
            status="active",
        )
        participant = Participant(
            exam_session_id=exam_session.id,
            student_id=student_id,
            join_status="joined",
        )
        session.add(student)
        session.add(participant)
        session.flush()
        monitoring_session, _ = service.get_or_create(
            session, participant_id=participant.id
        )
        session.commit()
        ms_id = monitoring_session.id
        worker_id = str(uuid.uuid4())
        generation = service.bind_worker(
            session, monitoring_session, worker_instance_id=worker_id
        )
        # move to ended (terminal)
        service.update_status(
            session, monitoring_session, status="ended"
        )
        session.commit()
        session.close()

        result = update_monitoring_session_status(
            Session,
            monitoring_session_id=ms_id,
            worker_instance_id=worker_id,
            worker_generation=generation,
            expected_statuses=(
                "connecting",
                "calibrating",
                "monitoring",
                "failed",
            ),
            new_status="failed",
        )
        self.assertEqual(result, StatusUpdateResult.INVALID_TRANSITION)

        check = Session()
        ms = check.get(
            __import__(
                "api.models.monitoring_session",
                fromlist=["MonitoringSession"],
            ).MonitoringSession,
            ms_id,
        )
        self.assertEqual(ms.status, "ended")
        check.close()
        engine.dispose()

    def test_processor_continues_after_handler_exception(self):
        calls = []

        def handler(report):
            if report.get("monitoring_session_id") == "ms-bad":
                raise RuntimeError("boom")
            calls.append(report.get("monitoring_session_id"))

        registry = WorkerRegistry()
        registry.set_failure_handler(handler)
        registry.report_worker_failure("ms-bad", "inst", 1)
        registry.report_worker_failure("ms-good", "inst", 2)
        self.assertTrue(
            registry.wait_for_failure_processing(timeout=3.0)
        )
        self.assertIn("ms-good", calls)

    def test_multiple_queued_failures_processed(self):
        calls = []

        def handler(report):
            calls.append(report.get("monitoring_session_id"))

        registry = WorkerRegistry()
        registry.set_failure_handler(handler)
        for i in range(3):
            registry.report_worker_failure(f"ms-q-{i}", "inst", i)
        self.assertTrue(
            registry.wait_for_failure_processing(timeout=3.0)
        )
        self.assertEqual(len(calls), 3)

    def test_processor_startup_and_shutdown_safe(self):
        registry = WorkerRegistry()
        self.assertTrue(registry.failure_processor_alive)
        registry.begin_shutdown()
        self.assertFalse(registry.failure_processor_alive)

    def test_pending_reports_at_shutdown_verified(self):
        calls = []

        def handler(report):
            calls.append(report.get("monitoring_session_id"))

        registry = WorkerRegistry()
        registry.set_failure_handler(handler)
        registry.report_worker_failure("ms-pending", "inst", 1)
        registry.begin_shutdown()
        self.assertIn("ms-pending", calls)


if __name__ == "__main__":
    unittest.main()
