"""Stage 8.3-L2: bounded session event worker tests.

Camera-free. Uses the real MonitoringEngine with stub detectors
and stub loggers, recording/failing adapters, and isolated
in-memory SQLite for the production adapter. Thread tests use
barriers and events, never sleeps, for synchronization.
"""

import threading
import time
import unittest
import uuid
from datetime import datetime, timezone
from unittest.mock import patch

from sqlalchemy import create_engine, event as sa_event, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

import api.models as models  # noqa: F401  (registers all tables)
from api.models import Base, MonitoringEvent, User, Exam

from monitoring.event_record import StructuredEventRecord
from monitoring.session_event_worker import (
    ConcurrentFrameSubmissionError,
    QueueBackedSink,
    SessionEventWorker,
    SqlAlchemyPersistenceAdapter,
    WorkerNotRunningError,
    WorkerState,
    _is_transient_database_error,
)

from tests.test_monitoring_engine import (
    EngineTestCase,
    StubEventLogger,
)


def make_record(event_type="NO_FACE_DETECTED", **overrides):
    values = {
        "id": str(uuid.uuid4()),
        "event_type": event_type,
        "description": "No face detected in the camera frame.",
        "confidence": None,
        "face_count": 0,
        "occurred_at": datetime(2026, 12, 15, 10, 30, tzinfo=timezone.utc),
    }
    values.update(overrides)
    return StructuredEventRecord(**values)


class RecordingAdapter:
    def __init__(self):
        self.batches = []
        self.lock = threading.Lock()

    def persist(self, monitoring_session_id, records):
        with self.lock:
            self.batches.append((monitoring_session_id, list(records)))
        return [record.id for record in records]

    def all_records(self):
        with self.lock:
            return [r for _, batch in self.batches for r in batch]


class FlakyAdapter:
    """Fails with a transient error N times, then succeeds."""

    def __init__(self, failures_before_success):
        self.failures_left = failures_before_success
        self.attempts = []
        self.saved = []
        self.lock = threading.Lock()

    def persist(self, monitoring_session_id, records):
        with self.lock:
            self.attempts.append(list(records))
            if self.failures_left > 0:
                self.failures_left -= 1
                raise OperationalError(
                    "INSERT", {}, Exception("connection lost"))
            self.saved.extend(records)
        return [record.id for record in records]


class AlwaysFailingAdapter:
    def __init__(self, error=None):
        self.error = error or OperationalError(
            "INSERT", {}, Exception("connection lost"))
        self.attempts = []
        self.lock = threading.Lock()

    def persist(self, monitoring_session_id, records):
        with self.lock:
            self.attempts.append(list(records))
        raise self.error


class BlockingAdapter:
    """Blocks inside persist until released by the test."""

    def __init__(self):
        self.entered = threading.Event()
        self.release = threading.Event()
        self.saved = []

    def persist(self, monitoring_session_id, records):
        self.entered.set()
        self.release.wait(timeout=10)
        self.saved.extend(records)
        return [record.id for record in records]


class WorkerTestCase(EngineTestCase):
    def make_worker(self, adapter, queue_capacity=256, **kwargs):
        captured = {}

        def factory(sink):
            captured["sink"] = sink
            engine = kwargs.pop("engine", None) or __import__(
                "monitoring.monitoring_engine",
                fromlist=["MonitoringEngine"]).MonitoringEngine(
                face_detector=self.faces,
                head_pose_detector=self.pose_detector,
                gaze_detector=self.gaze,
                event_logger=self.logger,
                event_sink=sink,
                head_movement_threshold=25.0,
                cooldown_seconds=kwargs.pop("cooldown_seconds", 0.0),
            )
            captured["engine"] = engine
            return engine

        worker = SessionEventWorker(
            monitoring_session_id="11111111-1111-4111-8111-111111111111",
            adapter=adapter,
            engine_factory=factory,
            queue_capacity=queue_capacity,
            **kwargs,
        )
        return worker, captured

    def stop_worker(self, worker):
        try:
            worker.stop()
        except Exception:
            pass


class ConstructionAndOwnershipTests(WorkerTestCase):
    def test_engine_built_with_queue_sink_injected(self):
        adapter = RecordingAdapter()
        worker, captured = self.make_worker(adapter)
        self.addCleanup(lambda: self.stop_worker(worker))
        self.assertIs(captured["sink"], worker.sink)
        self.assertIsInstance(captured["sink"], QueueBackedSink)
        self.assertIs(worker.engine.event_sink, captured["sink"])
        self.assertIs(captured["engine"], worker.engine)
        self.assertEqual(worker.state, WorkerState.CREATED)

    def test_one_engine_per_worker(self):
        adapter = RecordingAdapter()
        worker_a, captured_a = self.make_worker(adapter)
        worker_b, captured_b = self.make_worker(adapter)
        self.addCleanup(lambda: self.stop_worker(worker_a))
        self.addCleanup(lambda: self.stop_worker(worker_b))
        self.assertIsNot(worker_a.engine, worker_b.engine)
        self.assertIsNot(captured_a["engine"], captured_b["engine"])

    def test_submit_before_start_is_rejected(self):
        worker, _ = self.make_worker(RecordingAdapter())
        self.addCleanup(lambda: self.stop_worker(worker))
        with self.assertRaises(WorkerNotRunningError):
            worker.submit_frame(self.frame())

    def test_invalid_configuration_is_rejected(self):
        adapter = RecordingAdapter()
        for kwargs in (
            {"queue_capacity": 0},
            {"queue_capacity": True},
            {"max_batch_size": 0},
            {"max_attempts": -1},
            {"dead_letter_capacity": -1},
            {"drain_timeout_seconds": -1},
            {"retry_delays": (-0.1,)},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    self.make_worker(adapter, **kwargs)

    def test_concurrent_frame_submissions_are_rejected(self):
        adapter = RecordingAdapter()
        worker, _ = self.make_worker(adapter)
        self.addCleanup(lambda: self.stop_worker(worker))
        worker.start()

        entered = threading.Event()
        release = threading.Event()
        result = {}
        original = worker.engine.process_frame

        def slow_process(frame):
            entered.set()
            release.wait(timeout=10)
            return original(frame)

        worker.engine.process_frame = slow_process
        try:
            def first_call():
                try:
                    result["obs"] = worker.submit_frame(self.frame())
                except Exception as error:  # pragma: no cover
                    result["error"] = error

            thread = threading.Thread(target=first_call)
            thread.start()
            self.assertTrue(entered.wait(timeout=5))
            with self.assertRaises(ConcurrentFrameSubmissionError):
                worker.submit_frame(self.frame())
            release.set()
            thread.join(timeout=5)
            self.assertFalse(thread.is_alive())
            self.assertNotIn("error", result)
            self.assertIn("face_count", result["obs"])
        finally:
            release.set()
            worker.engine.process_frame = original


class QueueAndDeliveryTests(WorkerTestCase):
    def test_queue_fifo_ordering_and_batch_limit(self):
        adapter = RecordingAdapter()
        worker, _ = self.make_worker(adapter, max_batch_size=3)
        self.addCleanup(lambda: self.stop_worker(worker))
        worker.start()
        records = [make_record() for _ in range(7)]
        for record in records:
            worker.sink.emit(record)
        report = worker.stop()
        self.assertEqual(report["saved"], 7)
        saved = adapter.all_records()
        self.assertEqual([r.id for r in saved], [r.id for r in records])
        self.assertTrue(
            all(len(batch) <= 3 for _, batch in adapter.batches))

    def test_queue_overflow_retains_in_k2_and_never_blocks(self):
        adapter = RecordingAdapter()
        worker, _ = self.make_worker(adapter, queue_capacity=2)
        self.addCleanup(lambda: self.stop_worker(worker))
        # Not started: delivery thread cannot drain. Two fit, the
        # third must raise out of emit, so the engine K2 path is
        # exercised through a real frame instead below.
        blocking = BlockingAdapter()
        worker._adapter = blocking
        worker.start()
        records = [make_record() for _ in range(4)]
        worker.sink.emit(records[0])
        worker.sink.emit(records[1])
        self.assertTrue(blocking.entered.wait(timeout=5))
        # Delivery thread holds batch of 2, queue is empty again.
        # Fill the queue, then one more must fail into K2 via frame.
        worker.sink.emit(records[2])
        worker.sink.emit(make_record())
        self.faces.faces = []
        with patch("builtins.print"):
            observations = worker.submit_frame(self.frame())
        blocking.release.set()
        report = worker.stop()
        self.assertEqual(observations["face_count"], 0)
        # The frame-produced record could not enter the full queue,
        # so the engine retained it in K2.
        self.assertGreaterEqual(worker.engine.sink_failure_total_count, 1)
        self.assertEqual(report["saved"], 4)

    def test_frame_processing_never_calls_adapter(self):
        adapter = RecordingAdapter()
        worker, _ = self.make_worker(adapter)
        self.addCleanup(lambda: self.stop_worker(worker))
        worker.start()
        self.faces.faces = []
        observations = worker.submit_frame(self.frame())
        self.assertEqual(observations["recorded_events"], ["NO_FACE_DETECTED"])
        self.assertEqual(len(self.logger.events), 1)
        report = worker.stop()
        self.assertEqual(report["saved"], 1)

    def test_successful_persistence(self):
        adapter = RecordingAdapter()
        worker, _ = self.make_worker(adapter)
        self.addCleanup(lambda: self.stop_worker(worker))
        worker.start()
        record = make_record()
        worker.sink.emit(record)
        report = worker.stop()
        self.assertEqual(report["state"], "stopped")
        self.assertEqual(report["saved"], 1)
        self.assertEqual(adapter.all_records(), [record])


class RetryTests(WorkerTestCase):
    def test_transient_retry_preserves_identity(self):
        adapter = FlakyAdapter(failures_before_success=2)
        worker, _ = self.make_worker(
            adapter, retry_delays=(0.01, 0.01))
        self.addCleanup(lambda: self.stop_worker(worker))
        worker.start()
        record = make_record()
        worker.sink.emit(record)
        report = worker.stop()
        self.assertEqual(len(adapter.attempts), 3)
        for attempt in adapter.attempts:
            self.assertEqual(attempt[0].id, record.id)
            self.assertEqual(attempt[0].occurred_at, record.occurred_at)
        self.assertEqual(adapter.saved, [record])
        self.assertEqual(report["saved"], 1)
        self.assertEqual(report["dead_letter_failed"], 0)

    def test_permanent_failure_is_not_retried(self):
        error = ValueError("validation failed")
        adapter = AlwaysFailingAdapter(error)
        worker, _ = self.make_worker(
            adapter, retry_delays=(0.01, 0.01), max_attempts=3)
        self.addCleanup(lambda: self.stop_worker(worker))
        worker.start()
        record = make_record()
        worker.sink.emit(record)
        report = worker.stop()
        self.assertEqual(len(adapter.attempts), 1)
        self.assertEqual(report["saved"], 0)
        self.assertEqual(report["dead_letter_failed"], 1)
        self.assertEqual(report["dead_letter_retained"], 1)
        snapshot = worker.dead_letter_snapshot()
        self.assertEqual(snapshot[0][0][0].id, record.id)
        self.assertEqual(snapshot[0][1], "ValueError: validation failed")

    def test_transient_classification(self):
        from sqlalchemy.exc import IntegrityError

        self.assertTrue(_is_transient_database_error(
            OperationalError("s", {}, Exception("lost"))))
        self.assertFalse(_is_transient_database_error(
            IntegrityError("s", {}, Exception("dup"))))
        self.assertFalse(_is_transient_database_error(ValueError("bad")))
        self.assertFalse(_is_transient_database_error(
            RuntimeError("programming bug")))

    def test_transient_exhaustion_goes_to_dead_letter(self):
        adapter = AlwaysFailingAdapter()
        worker, _ = self.make_worker(
            adapter, retry_delays=(0.01, 0.01), max_attempts=3)
        self.addCleanup(lambda: self.stop_worker(worker))
        worker.start()
        worker.sink.emit(make_record())
        report = worker.stop()
        self.assertEqual(len(adapter.attempts), 3)
        self.assertEqual(report["dead_letter_failed"], 1)


class DeadLetterTests(WorkerTestCase):
    def test_bounded_dead_letter_overflow_counts_dropped(self):
        adapter = AlwaysFailingAdapter(ValueError("bad"))
        worker, _ = self.make_worker(
            adapter, dead_letter_capacity=1, max_batch_size=16)
        self.addCleanup(lambda: self.stop_worker(worker))
        worker.start()
        records = [make_record() for _ in range(2)]
        worker.sink.emit(records[0])
        # Wait until first batch is in dead letter (bounded poll on
        # an observable counter, not a fixed sleep).
        for _ in range(500):
            if worker.dead_letter_retained_count == 1:
                break
            threading.Event().wait(0.005)
        worker.sink.emit(records[1])
        for _ in range(500):
            if worker.dead_letter_failed_count == 2:
                break
            threading.Event().wait(0.005)
        report = worker.stop()
        self.assertEqual(report["dead_letter_retained"], 1)
        self.assertEqual(report["dead_letter_failed"], 2)
        self.assertEqual(report["dead_letter_dropped"], 1)


class K2RecoveryTests(WorkerTestCase):
    def test_k2_recovery_acknowledges_only_after_enqueue(self):
        adapter = RecordingAdapter()
        worker, _ = self.make_worker(adapter, queue_capacity=4)
        self.addCleanup(lambda: self.stop_worker(worker))
        worker.start()
        # Put one record in K2 by calling the engine retain path
        # directly, as a full-queue emit failure would.
        record = make_record()
        worker.engine._retain_sink_failure(record, RuntimeError("queue full"))
        self.assertEqual(worker.engine.retained_sink_failure_count, 1)
        recovered = worker.recover_engine_failures()
        self.assertEqual(recovered, [record])
        self.assertEqual(worker.engine.retained_sink_failure_count, 0)
        report = worker.stop()
        self.assertEqual(report["saved"], 1)
        self.assertEqual(adapter.all_records()[0].id, record.id)

    def test_k2_recovery_leaves_records_when_queue_full(self):
        adapter = RecordingAdapter()
        worker, _ = self.make_worker(adapter, queue_capacity=1)
        self.addCleanup(lambda: self.stop_worker(worker))
        blocker = BlockingAdapter()
        worker._adapter = blocker
        worker.start()
        first = make_record()
        worker.sink.emit(first)
        self.assertTrue(blocker.entered.wait(timeout=5))
        worker.sink.emit(make_record())  # fills queue (cap 1)
        stuck = make_record()
        worker.engine._retain_sink_failure(stuck, RuntimeError("queue full"))
        recovered = worker.recover_engine_failures()
        self.assertEqual(recovered, [])
        self.assertEqual(worker.engine.retained_sink_failure_count, 1)
        blocker.release.set()
        worker.stop()
        # Still in K2, never acknowledged.
        ids = [f.record.id for f in worker.engine.snapshot_sink_failures()]
        self.assertEqual(ids, [stuck.id])

    def test_concurrent_recovery_is_excluded(self):
        adapter = RecordingAdapter()
        worker, _ = self.make_worker(adapter)
        self.addCleanup(lambda: self.stop_worker(worker))
        worker.start()
        record = make_record()
        worker.engine._retain_sink_failure(record, RuntimeError("full"))
        # Hold the recovery lock, then a concurrent call must
        # return empty immediately instead of racing.
        worker._recovery_lock.acquire()
        try:
            self.assertEqual(worker.recover_engine_failures(), [])
        finally:
            worker._recovery_lock.release()
        self.assertEqual(worker.recover_engine_failures(), [record])
        worker.stop()


class ShutdownTests(WorkerTestCase):
    def test_shutdown_drains_and_closes_engine_exactly_once(self):
        adapter = RecordingAdapter()
        worker, _ = self.make_worker(adapter)
        worker.start()
        for _ in range(3):
            worker.sink.emit(make_record())
        closes = []
        original_close = worker.engine.close

        def counting_close():
            closes.append(1)
            return original_close()

        worker.engine.close = counting_close
        report = worker.stop()
        self.assertEqual(report["state"], "stopped")
        self.assertEqual(report["saved"], 3)
        self.assertEqual(len(closes), 1)
        # Idempotent second stop: no second close.
        report2 = worker.stop()
        self.assertEqual(len(closes), 1)
        self.assertEqual(report2["state"], "stopped")
        with self.assertRaises(WorkerNotRunningError):
            worker.submit_frame(self.frame())

    def test_shutdown_timeout_reports_failed_and_undelivered(self):
        adapter = BlockingAdapter()
        worker, _ = self.make_worker(
            adapter, drain_timeout_seconds=0.3, join_timeout_seconds=0.2)
        worker.start()
        record = make_record()
        worker.sink.emit(record)
        self.assertTrue(adapter.entered.wait(timeout=5))
        report = worker.stop()
        adapter.release.set()
        self.assertEqual(report["state"], "failed")
        self.assertIn(report["queued"] +
                      report["dead_letter_retained"] +
                      report["engine_k2_retained"] +
                      report["saved"], (0, 1))
        self.assertTrue(report["engine_closed"])
        self.assertEqual(worker.state, WorkerState.FAILED)

    def test_in_flight_frame_completes_before_engine_close(self):
        adapter = RecordingAdapter()
        worker, _ = self.make_worker(adapter)
        worker.start()
        entered = threading.Event()
        release = threading.Event()
        order = []
        original = worker.engine.process_frame
        original_close = worker.engine.close

        def slow(frame):
            entered.set()
            release.wait(timeout=10)
            order.append("frame-done")
            return original(frame)

        def closing():
            order.append("engine-closed")
            return original_close()

        worker.engine.process_frame = slow
        worker.engine.close = closing
        frame_thread = threading.Thread(
            target=lambda: worker.submit_frame(self.frame()))
        frame_thread.start()
        self.assertTrue(entered.wait(timeout=5))
        stopper = threading.Thread(target=worker.stop)
        stopper.start()
        # Stop must wait for the frame lock; release the frame.
        release.set()
        frame_thread.join(timeout=5)
        stopper.join(timeout=10)
        self.assertFalse(frame_thread.is_alive())
        self.assertFalse(stopper.is_alive())
        self.assertEqual(order, ["frame-done", "engine-closed"])

    def test_stop_before_start_closes_engine_once(self):
        adapter = RecordingAdapter()
        worker, _ = self.make_worker(adapter)
        closes = []
        original_close = worker.engine.close

        def counting_close():
            closes.append(1)
            return original_close()

        worker.engine.close = counting_close
        report = worker.stop()
        self.assertEqual(len(closes), 1)
        self.assertTrue(report["engine_closed"])


class ProductionAdapterTests(unittest.TestCase):
    """Real adapter over isolated SQLite."""

    def setUp(self):
        self.engine = create_engine("sqlite://")

        @sa_event.listens_for(self.engine, "connect")
        def _fk(dbapi_connection, _record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False)
        session = self.Session()
        user = User(
            id=str(uuid.uuid4()), email="s@example.com",
            full_name="Student", password_hash="hash", role="student")
        session.add(user)
        session.flush()
        exam = Exam(
            id=str(uuid.uuid4()), title="Exam",
            duration_minutes=60, created_by=user.id)
        session.add(exam)
        session.flush()
        from api.models import MonitoringSession, Participant, ExamSession
        exam_session = ExamSession(
            id=str(uuid.uuid4()), exam_id=exam.id,
            scheduled_start=datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc),
            scheduled_end=datetime(2026, 12, 15, 11, 0, tzinfo=timezone.utc))
        session.add(exam_session)
        session.flush()
        participant = Participant(
            id=str(uuid.uuid4()), exam_session_id=exam_session.id,
            student_id=user.id)
        session.add(participant)
        session.flush()
        monitoring = MonitoringSession(
            id=str(uuid.uuid4()), participant_id=participant.id)
        session.add(monitoring)
        session.flush()
        self.session_id = monitoring.id
        session.commit()
        session.close()
        self.adapter = SqlAlchemyPersistenceAdapter(self.Session)

    def tearDown(self):
        pass

    def count_events(self):
        session = self.Session()
        try:
            return len(list(session.scalars(select(MonitoringEvent))))
        finally:
            session.close()

    def test_persists_batch_and_returns_ids(self):
        records = [make_record(), make_record()]
        ids = self.adapter.persist(self.session_id, records)
        self.assertEqual(ids, [r.id for r in records])
        self.assertEqual(self.count_events(), 2)

    def test_rollback_on_failure_leaves_no_partial_batch(self):
        good = make_record()
        bad = make_record(description="")  # empty description fails validation
        with self.assertRaises(ValueError):
            self.adapter.persist(self.session_id, [good, bad])
        self.assertEqual(self.count_events(), 0)
        # Session factory still works after rollback.
        ids = self.adapter.persist(self.session_id, [good])
        self.assertEqual(ids, [good.id])
        self.assertEqual(self.count_events(), 1)

    def test_ambiguous_commit_retry_is_idempotent(self):
        record = make_record()
        ids = self.adapter.persist(self.session_id, [record])
        self.assertEqual(ids, [record.id])
        # Retry with the same record (lost acknowledgement):
        # service returns the existing row, no second row.
        ids2 = self.adapter.persist(self.session_id, [record])
        self.assertEqual(ids2, [record.id])
        self.assertEqual(self.count_events(), 1)

    def test_missing_monitoring_session_raises_and_rolls_back(self):
        with self.assertRaises(ValueError):
            self.adapter.persist(
                str(uuid.uuid4()), [make_record()])
        self.assertEqual(self.count_events(), 0)

    def test_rollback_failure_does_not_mask_original_error(self):
        class RollingSession(Session):
            def rollback(self):
                raise RuntimeError("rollback failed")

        factory = sessionmaker(
            bind=self.engine,
            expire_on_commit=False,
            class_=RollingSession,
        )
        adapter = SqlAlchemyPersistenceAdapter(factory)
        with patch("builtins.print"):
            with self.assertRaises(ValueError):
                adapter.persist(
                    self.session_id, [make_record(description="")])
        self.assertEqual(self.count_events(), 0)

    def test_rollback_and_close_failures_do_not_mask_original_error(self):
        class BrokenSession(Session):
            closed = False

            def rollback(self):
                raise RuntimeError("rollback failed")

            def close(self):
                BrokenSession.closed = True
                raise RuntimeError("close failed")

        factory = sessionmaker(
            bind=self.engine,
            expire_on_commit=False,
            class_=BrokenSession,
        )
        adapter = SqlAlchemyPersistenceAdapter(factory)
        with patch("builtins.print"):
            with self.assertRaises(ValueError):
                adapter.persist(
                    self.session_id, [make_record(description="")])
        self.assertTrue(BrokenSession.closed)
        self.assertEqual(self.count_events(), 0)

    def test_close_failure_does_not_lose_successful_persist(self):
        class CloseFailsSession(Session):
            closed = False

            def close(self):
                CloseFailsSession.closed = True
                raise RuntimeError("close failed")

        factory = sessionmaker(
            bind=self.engine,
            expire_on_commit=False,
            class_=CloseFailsSession,
        )
        adapter = SqlAlchemyPersistenceAdapter(factory)
        record = make_record()
        with patch("builtins.print"):
            ids = adapter.persist(self.session_id, [record])
        self.assertEqual(ids, [record.id])
        self.assertTrue(CloseFailsSession.closed)
        self.assertEqual(self.count_events(), 1)


class DesktopCompatibilityTests(WorkerTestCase):
    def test_no_sink_engine_still_behaves_as_before(self):
        self.assertIsNone(self.engine.event_sink)
        self.faces.faces = []
        observations = self.engine.process_frame(self.frame())
        self.assertEqual(observations["recorded_events"], ["NO_FACE_DETECTED"])
        self.assertEqual(len(self.logger.events), 1)


class Stage83M2ReliabilityTests(WorkerTestCase):
    """Deterministic camera-free tests for audit fixes F1-F7."""

    def wait_until(self, predicate, timeout=2.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return True
            threading.Event().wait(0.002)
        return predicate()

    # -- F1 -----------------------------------------------------------

    def test_inflight_frame_emits_during_shutdown_and_is_delivered(self):
        adapter = RecordingAdapter()
        worker, _ = self.make_worker(adapter)
        worker.start()
        entered = threading.Event()
        release = threading.Event()
        original = worker.engine.process_frame

        def slow(frame):
            entered.set()
            release.wait(timeout=10)
            return original(frame)

        worker.engine.process_frame = slow
        self.faces.faces = []
        frame_thread = threading.Thread(
            target=lambda: worker.submit_frame(self.frame()))
        frame_thread.start()
        self.assertTrue(entered.wait(timeout=5))
        reports = []
        stopper = threading.Thread(
            target=lambda: reports.append(worker.stop()))
        stopper.start()
        self.assertTrue(self.wait_until(
            lambda: worker.state is WorkerState.STOPPING))
        self.assertTrue(worker._frame_active)
        release.set()
        frame_thread.join(timeout=5)
        stopper.join(timeout=5)
        self.assertFalse(frame_thread.is_alive())
        self.assertFalse(stopper.is_alive())
        report = reports[0]
        self.assertEqual(report["state"], "stopped")
        self.assertEqual(report["saved"], 1)
        self.assertFalse(report["delivery_thread_alive"])
        self.assertFalse(report["frame_active"])
        self.assertEqual(len(adapter.all_records()), 1)

    def test_no_new_frame_accepted_after_shutdown_begins(self):
        adapter = RecordingAdapter()
        worker, _ = self.make_worker(adapter)
        worker.start()
        entered = threading.Event()
        release = threading.Event()
        original = worker.engine.process_frame

        def slow(frame):
            entered.set()
            release.wait(timeout=10)
            return original(frame)

        worker.engine.process_frame = slow
        self.faces.faces = []
        frame_thread = threading.Thread(
            target=lambda: worker.submit_frame(self.frame()))
        frame_thread.start()
        self.assertTrue(entered.wait(timeout=5))
        stopper = threading.Thread(target=worker.stop)
        stopper.start()
        self.assertTrue(self.wait_until(
            lambda: worker.state is WorkerState.STOPPING))
        with self.assertRaises(WorkerNotRunningError):
            worker.submit_frame(self.frame())
        release.set()
        frame_thread.join(timeout=5)
        stopper.join(timeout=5)

    # -- F2 -----------------------------------------------------------

    def test_stop_before_start_prevents_delivery_thread_creation(self):
        worker, _ = self.make_worker(RecordingAdapter())
        report = worker.stop()
        self.assertIsNone(worker._delivery_thread)
        self.assertTrue(report["shutdown_complete"])
        with self.assertRaises(WorkerNotRunningError):
            worker.start()
        self.assertIsNone(worker._delivery_thread)
        self.assertEqual(worker.state, WorkerState.STOPPED)

    def test_concurrent_start_and_stop_account_for_delivery_thread(self):
        real_thread = threading.Thread
        started = threading.Event()
        release_start = threading.Event()

        class SlowStartThread(real_thread):
            def start(self):
                started.set()
                release_start.wait(timeout=10)
                super().start()

        worker, _ = self.make_worker(RecordingAdapter())
        with patch(
            "monitoring.session_event_worker.threading.Thread",
            SlowStartThread,
        ):
            starter = real_thread(target=worker.start)
            starter.start()
            self.assertTrue(started.wait(timeout=5))
            reports = []
            stopper = real_thread(
                target=lambda: reports.append(worker.stop()))
            stopper.start()
            threading.Event().wait(0.05)
            # stop cannot finish while start holds the state lock
            # between changing state and starting the thread.
            self.assertEqual(reports, [])
            release_start.set()
            starter.join(timeout=5)
            stopper.join(timeout=5)
        self.assertFalse(starter.is_alive())
        self.assertFalse(stopper.is_alive())
        self.assertEqual(len(reports), 1)
        self.assertEqual(reports[0]["state"], "stopped")
        self.assertTrue(reports[0]["shutdown_complete"])
        self.assertIsNotNone(worker._delivery_thread)
        self.assertFalse(worker._delivery_thread.is_alive())

    # -- F3 -----------------------------------------------------------

    def test_unexpected_delivery_exception_sets_failure_state(self):
        adapter = FlakyAdapter(failures_before_success=2)
        worker, _ = self.make_worker(
            adapter, retry_delays=(0.01, 0.01), max_attempts=3)
        self.addCleanup(lambda: self.stop_worker(worker))
        worker.start()

        def boom(attempts_done):
            raise RuntimeError("unexpected delivery bug")

        worker._retry_delay = boom
        with patch("builtins.print"):
            worker.sink.emit(make_record())
            self.assertTrue(self.wait_until(
                lambda: worker.state is WorkerState.FAILED))
        report = worker.shutdown_report()
        self.assertIn(
            "RuntimeError: unexpected delivery bug",
            report["delivery_error"])
        self.assertEqual(report["dead_letter_retained"], 1)
        self.assertEqual(len(adapter.attempts), 1)
        final = worker.stop()
        self.assertFalse(final["delivery_thread_alive"])
        self.assertEqual(final["dead_letter_retained"], 1)
        self.assertIn("RuntimeError", final["delivery_error"])
        with self.assertRaises(WorkerNotRunningError):
            worker.submit_frame(self.frame())

    def test_keyboard_interrupt_is_not_swallowed_by_delivery_loop(self):
        class InterruptAdapter:
            def __init__(self):
                self.entered = threading.Event()

            def persist(self, monitoring_session_id, records):
                self.entered.set()
                raise KeyboardInterrupt("stop now")

        adapter = InterruptAdapter()
        worker, _ = self.make_worker(adapter, retry_delays=(0.01,))
        captured = []
        original_hook = threading.excepthook
        threading.excepthook = lambda args: captured.append(args.exc_type)
        try:
            worker.start()
            worker.sink.emit(make_record())
            self.assertTrue(adapter.entered.wait(timeout=5))
            worker._delivery_thread.join(timeout=5)
        finally:
            threading.excepthook = original_hook
            self.stop_worker(worker)
        self.assertIn(KeyboardInterrupt, captured)

    # -- F4 -----------------------------------------------------------

    def test_blocked_adapter_reports_timeout_truthfully(self):
        adapter = BlockingAdapter()
        worker, _ = self.make_worker(
            adapter,
            drain_timeout_seconds=0.1,
            join_timeout_seconds=0.1,
        )
        self.addCleanup(lambda: self.stop_worker(worker))
        worker.start()
        worker.sink.emit(make_record())
        self.assertTrue(adapter.entered.wait(timeout=5))
        with patch("builtins.print"):
            report = worker.stop()
        self.assertEqual(report["state"], "failed")
        self.assertTrue(report["delivery_thread_alive"])
        self.assertFalse(report["shutdown_complete"])
        self.assertEqual(report["in_flight"], 1)
        self.assertEqual(report["saved"], 0)
        self.assertTrue(report["engine_closed"])
        self.assertFalse(report["frame_active"])
        adapter.release.set()

    def test_second_stop_joins_previously_timed_out_thread(self):
        adapter = BlockingAdapter()
        worker, _ = self.make_worker(
            adapter,
            drain_timeout_seconds=0.05,
            join_timeout_seconds=0.05,
        )
        self.addCleanup(lambda: self.stop_worker(worker))
        worker.start()
        worker.sink.emit(make_record())
        self.assertTrue(adapter.entered.wait(timeout=5))
        with patch("builtins.print"):
            first = worker.stop()
        self.assertTrue(first["delivery_thread_alive"])
        self.assertEqual(first["saved"], 0)
        self.assertFalse(first["shutdown_complete"])
        adapter.release.set()
        with patch("builtins.print"):
            second = worker.stop()
        self.assertFalse(second["delivery_thread_alive"])
        self.assertTrue(second["shutdown_complete"])
        self.assertEqual(second["saved"], 1)
        self.assertEqual(second["state"], "stopped")
        # The first report is an immutable snapshot.
        self.assertEqual(first["saved"], 0)

    # -- F5 -----------------------------------------------------------

    def test_retry_backoff_wakes_promptly_on_shutdown_cancellation(self):
        adapter = AlwaysFailingAdapter()
        worker, _ = self.make_worker(
            adapter,
            retry_delays=(10.0,),
            max_attempts=3,
            drain_timeout_seconds=0.05,
            join_timeout_seconds=1.0,
        )
        self.addCleanup(lambda: self.stop_worker(worker))
        worker.start()
        worker.sink.emit(make_record())
        self.assertTrue(self.wait_until(
            lambda: len(adapter.attempts) == 1))
        with patch("builtins.print"):
            started = time.monotonic()
            report = worker.stop()
            elapsed = time.monotonic() - started
        self.assertLess(elapsed, 2.0)
        self.assertEqual(len(adapter.attempts), 1)
        self.assertEqual(report["dead_letter_failed"], 1)
        self.assertEqual(report["delivery_cancelled_batches"], 1)
        self.assertFalse(report["delivery_thread_alive"])
        self.assertEqual(report["state"], "stopped")

    # -- F6 -----------------------------------------------------------

    def test_concurrent_stop_calls_share_one_shutdown(self):
        adapter = RecordingAdapter()
        worker, _ = self.make_worker(adapter)
        worker.start()
        worker.sink.emit(make_record())
        closes = []
        close_entered = threading.Event()
        release_close = threading.Event()
        original_close = worker.engine.close

        def counting_close():
            closes.append(1)
            close_entered.set()
            release_close.wait(timeout=10)
            return original_close()

        worker.engine.close = counting_close
        barrier = threading.Barrier(2)
        reports = []

        def do_stop():
            barrier.wait(timeout=5)
            reports.append(worker.stop())

        threads = [threading.Thread(target=do_stop) for _ in range(2)]
        for thread in threads:
            thread.start()
        self.assertTrue(close_entered.wait(timeout=5))
        release_close.set()
        for thread in threads:
            thread.join(timeout=5)
            self.assertFalse(thread.is_alive())
        self.assertEqual(len(closes), 1)
        self.assertEqual(len(reports), 2)
        self.assertEqual(reports[0], reports[1])
        self.assertEqual(reports[0]["state"], "stopped")
        self.assertEqual(reports[0]["saved"], 1)

    # -- F7 -----------------------------------------------------------

    def test_blocked_frame_causes_bounded_shutdown_without_engine_close(self):
        adapter = RecordingAdapter()
        worker, _ = self.make_worker(
            adapter, drain_timeout_seconds=0.1, join_timeout_seconds=0.1)
        worker.start()
        entered = threading.Event()
        release = threading.Event()
        order = []
        original_frame = worker.engine.process_frame
        original_close = worker.engine.close

        def slow(frame):
            entered.set()
            release.wait(timeout=10)
            order.append("frame-done")
            return original_frame(frame)

        def closing():
            order.append("engine-closed")
            return original_close()

        worker.engine.process_frame = slow
        worker.engine.close = closing
        self.faces.faces = []
        frame_thread = threading.Thread(
            target=lambda: worker.submit_frame(self.frame()))
        frame_thread.start()
        self.assertTrue(entered.wait(timeout=5))
        with patch("builtins.print"):
            started = time.monotonic()
            report = worker.stop()
            elapsed = time.monotonic() - started
        self.assertLess(elapsed, 2.0)
        self.assertEqual(report["state"], "failed")
        self.assertTrue(report["frame_active"])
        self.assertFalse(report["engine_closed"])
        self.assertFalse(report["shutdown_complete"])
        self.assertNotIn("engine-closed", order)
        with self.assertRaises(WorkerNotRunningError):
            worker.submit_frame(self.frame())
        release.set()
        frame_thread.join(timeout=5)
        self.assertFalse(frame_thread.is_alive())
        with patch("builtins.print"):
            second = worker.stop()
        self.assertEqual(order, ["frame-done", "engine-closed"])
        self.assertTrue(second["engine_closed"])
        self.assertFalse(second["frame_active"])
        self.assertTrue(second["shutdown_complete"])
        self.assertEqual(second["saved"], 1)
        self.assertEqual(second["state"], "stopped")

    def test_engine_close_happens_exactly_once_after_frame_ended(self):
        adapter = RecordingAdapter()
        worker, _ = self.make_worker(
            adapter, drain_timeout_seconds=0.1, join_timeout_seconds=0.1)
        worker.start()
        entered = threading.Event()
        release = threading.Event()
        closes = []
        order = []
        original_frame = worker.engine.process_frame
        original_close = worker.engine.close

        def slow(frame):
            entered.set()
            release.wait(timeout=10)
            order.append("frame-done")
            return original_frame(frame)

        def counting_close():
            closes.append(1)
            order.append("engine-closed")
            return original_close()

        worker.engine.process_frame = slow
        worker.engine.close = counting_close
        self.faces.faces = []
        frame_thread = threading.Thread(
            target=lambda: worker.submit_frame(self.frame()))
        frame_thread.start()
        self.assertTrue(entered.wait(timeout=5))
        with patch("builtins.print"):
            first = worker.stop()
        self.assertFalse(first["engine_closed"])
        self.assertEqual(closes, [])
        release.set()
        frame_thread.join(timeout=5)
        with patch("builtins.print"):
            second = worker.stop()
            third = worker.stop()
        self.assertEqual(len(closes), 1)
        self.assertEqual(order, ["frame-done", "engine-closed"])
        self.assertTrue(second["engine_closed"])
        self.assertEqual(third["state"], "stopped")
        self.assertEqual(third["saved"], 1)

    # -- Existing queue and K2 behavior regression --------------------

    def test_queue_and_k2_recovery_remain_reliable_through_shutdown(self):
        adapter = RecordingAdapter()
        worker, _ = self.make_worker(
            adapter, queue_capacity=8, max_batch_size=2)
        worker.start()
        retained = [make_record(), make_record()]
        for record in retained:
            worker.engine._retain_sink_failure(
                record, RuntimeError("queue full"))
        recovered = worker.recover_engine_failures()
        self.assertEqual(
            [r.id for r in recovered], [r.id for r in retained])
        extra = make_record()
        worker.sink.emit(extra)
        report = worker.stop()
        self.assertEqual(report["saved"], 3)
        self.assertEqual(report["engine_k2_retained"], 0)
        self.assertEqual(report["state"], "stopped")
        self.assertEqual(
            [r.id for r in adapter.all_records()],
            [r.id for r in retained] + [extra.id])


class Stage83M3ReliabilityTests(WorkerTestCase):
    """Deterministic camera-free tests for audit fixes F8-F17."""

    def wait_until(self, predicate, timeout=2.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return True
            threading.Event().wait(0.002)
        return predicate()

    # -- F8 -----------------------------------------------------------

    def test_recovery_rejected_before_start_and_keeps_k2(self):
        worker, _ = self.make_worker(RecordingAdapter())
        self.addCleanup(lambda: self.stop_worker(worker))
        record = make_record()
        worker.engine._retain_sink_failure(
            record, RuntimeError("queue full"))
        self.assertEqual(worker.recover_engine_failures(), [])
        self.assertEqual(worker.engine.retained_sink_failure_count, 1)
        self.assertEqual(worker.queued_count(), 0)

    def test_recovery_rejected_after_stop_and_keeps_k2(self):
        worker, _ = self.make_worker(RecordingAdapter())
        self.addCleanup(lambda: self.stop_worker(worker))
        worker.start()
        record = make_record()
        worker.engine._retain_sink_failure(
            record, RuntimeError("queue full"))
        with patch("builtins.print"):
            worker.stop()
        self.assertEqual(worker.recover_engine_failures(), [])
        self.assertEqual(worker.engine.retained_sink_failure_count, 1)

    def test_recovery_rejected_while_stopping(self):
        adapter = RecordingAdapter()
        worker, _ = self.make_worker(adapter)
        self.addCleanup(lambda: self.stop_worker(worker))
        worker.start()
        entered = threading.Event()
        release = threading.Event()
        original = worker.engine.process_frame

        def slow(frame):
            entered.set()
            release.wait(timeout=10)
            return original(frame)

        worker.engine.process_frame = slow
        self.faces.faces = []
        frame_thread = threading.Thread(
            target=lambda: worker.submit_frame(self.frame()))
        frame_thread.start()
        self.assertTrue(entered.wait(timeout=5))
        stopper = threading.Thread(target=worker.stop)
        stopper.start()
        self.assertTrue(self.wait_until(
            lambda: worker.state is WorkerState.STOPPING))
        record = make_record()
        worker.engine._retain_sink_failure(
            record, RuntimeError("queue full"))
        self.assertEqual(worker.recover_engine_failures(), [])
        self.assertEqual(worker.engine.retained_sink_failure_count, 1)
        release.set()
        frame_thread.join(timeout=5)
        stopper.join(timeout=5)

    # -- F9 -----------------------------------------------------------

    def test_sink_rejects_emit_before_start(self):
        worker, _ = self.make_worker(RecordingAdapter())
        self.addCleanup(lambda: self.stop_worker(worker))
        with self.assertRaises(WorkerNotRunningError):
            worker.sink.emit(make_record())
        self.assertEqual(worker.queued_count(), 0)

    def test_sink_rejects_emit_after_stop(self):
        adapter = RecordingAdapter()
        worker, _ = self.make_worker(adapter)
        worker.start()
        with patch("builtins.print"):
            worker.stop()
        with self.assertRaises(WorkerNotRunningError):
            worker.sink.emit(make_record())
        self.assertEqual(worker.queued_count(), 0)
        self.assertEqual(adapter.all_records(), [])

    # -- F10 ----------------------------------------------------------

    def test_stop_state_failed_when_dead_letter_retained(self):
        adapter = AlwaysFailingAdapter(ValueError("bad"))
        worker, _ = self.make_worker(adapter, dead_letter_capacity=1)
        self.addCleanup(lambda: self.stop_worker(worker))
        worker.start()
        worker.sink.emit(make_record())
        self.assertTrue(self.wait_until(
            lambda: worker.dead_letter_failed_count == 1))
        with patch("builtins.print"):
            report = worker.stop()
        self.assertEqual(report["dead_letter_retained"], 1)
        self.assertEqual(report["state"], "failed")

    def test_stop_state_failed_when_dead_letter_drops_record(self):
        adapter = AlwaysFailingAdapter(ValueError("bad"))
        worker, _ = self.make_worker(adapter, dead_letter_capacity=0)
        self.addCleanup(lambda: self.stop_worker(worker))
        worker.start()
        worker.sink.emit(make_record())
        self.assertTrue(self.wait_until(
            lambda: worker.dead_letter_failed_count == 1))
        with patch("builtins.print"):
            report = worker.stop()
        self.assertEqual(report["dead_letter_retained"], 0)
        self.assertEqual(report["dead_letter_dropped"], 1)
        self.assertEqual(report["dead_letter_failed"], 1)
        self.assertEqual(report["state"], "failed")

    def test_stop_state_failed_when_delivery_error_without_retained_batch(self):
        worker, _ = self.make_worker(RecordingAdapter())
        self.addCleanup(lambda: self.stop_worker(worker))

        def boom():
            raise RuntimeError("loop bug")

        worker._run_delivery_loop = boom
        with patch("builtins.print"):
            worker.start()
            self.assertTrue(self.wait_until(
                lambda: worker.state is WorkerState.FAILED))
            report = worker.stop()
        self.assertEqual(report["dead_letter_retained"], 0)
        self.assertIsNotNone(report["delivery_error"])
        self.assertIn("RuntimeError: loop bug", report["delivery_error"])
        self.assertEqual(report["state"], "failed")

    # -- F11 ----------------------------------------------------------

    def test_undelivered_ids_are_deduplicated_across_queue_and_k2(self):
        worker, _ = self.make_worker(RecordingAdapter())
        self.addCleanup(lambda: self.stop_worker(worker))
        record = make_record()
        worker._queue.put_nowait(record)
        worker.engine._retain_sink_failure(
            record, RuntimeError("queue full"))
        self.assertEqual(
            worker.undelivered_record_ids(), [record.id])

    def test_report_and_undelivered_snapshot_during_inflight_batch(self):
        adapter = BlockingAdapter()
        worker, _ = self.make_worker(
            adapter,
            drain_timeout_seconds=0.05,
            join_timeout_seconds=0.05,
        )
        self.addCleanup(lambda: self.stop_worker(worker))
        worker.start()
        record = make_record()
        worker.sink.emit(record)
        self.assertTrue(adapter.entered.wait(timeout=5))
        report = worker.shutdown_report()
        self.assertEqual(report["in_flight"], 1)
        self.assertFalse(report["frame_active"])
        self.assertFalse(report["engine_closed"])
        self.assertEqual(worker.undelivered_record_ids(), [record.id])
        adapter.release.set()
        with patch("builtins.print"):
            worker.stop()

    # -- F12 ----------------------------------------------------------

    def test_non_finite_timeouts_and_delays_are_rejected(self):
        adapter = RecordingAdapter()
        for kwargs in (
            {"drain_timeout_seconds": float("nan")},
            {"drain_timeout_seconds": float("inf")},
            {"join_timeout_seconds": float("nan")},
            {"join_timeout_seconds": float("inf")},
            {"retry_delays": (float("nan"),)},
            {"retry_delays": (float("inf"),)},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    self.make_worker(adapter, **kwargs)

    def test_invalid_retry_delays_type_is_rejected(self):
        adapter = RecordingAdapter()
        for bad in (1, "0.1", None, object()):
            with self.subTest(retry_delays=bad):
                with self.assertRaises(ValueError):
                    self.make_worker(adapter, retry_delays=bad)

    def test_finite_zero_timeouts_and_list_delays_are_accepted(self):
        worker, _ = self.make_worker(
            RecordingAdapter(),
            drain_timeout_seconds=0,
            join_timeout_seconds=0.1,
            retry_delays=[0, 0.5],
        )
        self.addCleanup(lambda: self.stop_worker(worker))
        self.assertEqual(worker.retry_delays, (0, 0.5))

    # -- F13 ----------------------------------------------------------

    def test_start_failure_resets_state_and_stop_cleans_up_safely(self):
        real_thread = threading.Thread

        class FailingStartThread(real_thread):
            def start(self):
                raise RuntimeError("cannot start thread")

        worker, _ = self.make_worker(RecordingAdapter())
        closes = []
        original_close = worker.engine.close

        def counting_close():
            closes.append(1)
            return original_close()

        worker.engine.close = counting_close
        with patch(
            "monitoring.session_event_worker.threading.Thread",
            FailingStartThread,
        ):
            with self.assertRaises(RuntimeError):
                worker.start()
        self.assertEqual(worker.state, WorkerState.CREATED)
        self.assertIsNone(worker._delivery_thread)
        self.assertFalse(worker._delivery_thread_started)
        report = worker.stop()
        self.assertEqual(len(closes), 1)
        self.assertTrue(report["shutdown_complete"])
        self.assertEqual(report["state"], "stopped")

    def test_stop_never_joins_an_unstarted_thread(self):
        worker, _ = self.make_worker(RecordingAdapter())
        self.addCleanup(lambda: self.stop_worker(worker))
        unstarted = threading.Thread(target=lambda: None, daemon=True)
        worker._delivery_thread = unstarted
        worker._delivery_thread_started = False
        worker._state = WorkerState.RUNNING
        report = worker.stop()
        self.assertTrue(report["shutdown_complete"])
        self.assertTrue(report["engine_closed"])
        self.assertEqual(report["state"], "stopped")

    # -- F14 ----------------------------------------------------------

    def test_build_session_worker_separates_worker_and_engine_config(self):
        from monitoring.session_event_worker import build_session_worker

        adapter = RecordingAdapter()
        worker = build_session_worker(
            monitoring_session_id="11111111-1111-4111-8111-111111111111",
            adapter=adapter,
            event_logger=self.logger,
            sink_failure_capacity=32,
            queue_capacity=4,
            max_batch_size=2,
            max_attempts=5,
            retry_delays=(0.1, 0.2),
            drain_timeout_seconds=1.5,
            join_timeout_seconds=0.5,
            dead_letter_capacity=8,
            face_detector=self.faces,
            head_pose_detector=self.pose_detector,
            gaze_detector=self.gaze,
            cooldown_seconds=0.0,
        )
        try:
            self.assertEqual(worker.queue_capacity, 4)
            self.assertEqual(worker.max_batch_size, 2)
            self.assertEqual(worker.max_attempts, 5)
            self.assertEqual(worker.retry_delays, (0.1, 0.2))
            self.assertEqual(worker.drain_timeout_seconds, 1.5)
            self.assertEqual(worker.join_timeout_seconds, 0.5)
            self.assertEqual(worker.engine.sink_failure_capacity, 32)
            self.assertEqual(worker.engine.cooldown_seconds, 0.0)
            self.assertIs(worker.engine.event_sink, worker.sink)
        finally:
            with patch("builtins.print"):
                worker.stop()

    # -- F15 ----------------------------------------------------------

    def test_saved_count_does_not_overcount_duplicate_delivery(self):
        adapter = RecordingAdapter()
        worker, _ = self.make_worker(adapter, max_batch_size=1)
        worker.start()
        record = make_record()
        worker.sink.emit(record)
        worker.sink.emit(record)
        report = worker.stop()
        self.assertEqual(len(adapter.batches), 2)
        self.assertEqual(report["saved"], 1)
        self.assertEqual(worker.saved_count, 1)

    # -- F17 ----------------------------------------------------------

    def test_k2_recovered_record_is_delivered_after_newer_queued_record(self):
        adapter = RecordingAdapter()
        worker, _ = self.make_worker(adapter)
        worker.start()
        newer = make_record(
            occurred_at=datetime(2026, 12, 15, 10, 35, tzinfo=timezone.utc))
        older = make_record(
            occurred_at=datetime(2026, 12, 15, 10, 30, tzinfo=timezone.utc))
        worker.sink.emit(newer)
        worker.engine._retain_sink_failure(
            older, RuntimeError("queue full"))
        recovered = worker.recover_engine_failures()
        self.assertEqual(recovered, [older])
        report = worker.stop()
        saved = adapter.all_records()
        self.assertEqual([r.id for r in saved], [newer.id, older.id])
        self.assertLess(saved[1].occurred_at, saved[0].occurred_at)
        self.assertEqual(report["state"], "stopped")


if __name__ == "__main__":
    unittest.main()
