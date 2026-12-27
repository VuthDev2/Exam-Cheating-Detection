"""Bounded per-session event worker (Stage 8.3-L2).

One worker owns exactly one MonitoringEngine and one monitoring
session. Frame processing and database persistence never share a
thread:

    frame caller -> worker.submit_frame() -> engine.process_frame()
                                                | CSV write first
                                                v emit(record)
                                           bounded FIFO queue
                                                |
    delivery thread -> persist batches -> adapter (owns session)

Ownership rules:

- Only the worker calls ``process_frame()`` and ``close()`` on its
  engine. Frame access is serialized with a non-blocking lock; a
  concurrent submission is rejected, never queued.
- The engine is built with the queue sink already injected. The
  sink is never replaced after construction.
- ``emit()`` only does a non-blocking queue put. It never blocks,
  never retries, and never touches a database. On a full queue it
  raises ``queue.Full`` so the engine's K2 failure store retains
  the record.
- The worker owns transactions through its persistence adapter:
  one fresh session per attempt, commit only after the service
  succeeds, rollback on every exception, session always closed.
- Delivery to the sink or the queue means "handed off", never
  "saved in the database". Undelivered records live only in
  bounded in-memory storage (queue, K2 store, dead-letter store).
- The worker does not own the external frame-source thread. The
  caller stops and joins that source; shutdown waits for any
  in-flight frame call before closing the engine exactly once.
"""

import math
import queue
import threading
import time
from enum import Enum

from monitoring.event_record import SinkFailure, StructuredEventRecord
from monitoring.performance_metrics import frame_metrics

# SQLAlchemy is imported lazily inside the production adapter so
# importing this module (desktop path, tests) needs no database
# configuration and no connection.
# Defaults (configurable, validated in the worker constructor).
DEFAULT_QUEUE_CAPACITY = 256
DEFAULT_MAX_BATCH_SIZE = 16
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_RETRY_DELAYS = (0.2, 1.0)
DEFAULT_DRAIN_TIMEOUT_SECONDS = 5.0
DEFAULT_JOIN_TIMEOUT_SECONDS = 2.0
DEFAULT_DEAD_LETTER_CAPACITY = 256


class WorkerState(Enum):
    CREATED = "created"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    FAILED = "failed"


class WorkerNotRunningError(RuntimeError):
    """Raised when work is submitted before start or after stopping."""


class ConcurrentFrameSubmissionError(RuntimeError):
    """Raised when a frame is already being processed."""


class _DeliveryCancelled(Exception):
    """Compact reason stored when shutdown cancels delivery work."""


class QueueBackedSink:
    """Engine sink that hands records to the worker queue.

    ``emit`` returns only after the record is queued, and raises
    ``queue.Full`` when the queue is full. It never blocks. When
    an ``accepts`` callback is given and returns False, ``emit``
    raises ``WorkerNotRunningError`` and writes nothing to the
    queue, so the engine's K2 failure path can retain the record.
    """

    def __init__(self, event_queue, accepts=None):
        self._queue = event_queue
        self._accepts = accepts

    def emit(self, record):
        if self._accepts is not None and not self._accepts():
            raise WorkerNotRunningError(
                "worker is no longer accepting event records")
        self._queue.put_nowait(record)
        frame_metrics.increment("events_queued")
        frame_metrics.record_queue_depth(self._queue.qsize())


class SqlAlchemyPersistenceAdapter:
    """Production adapter: persists one batch per attempt.

    The worker owns retry decisions and the transaction boundary
    starts here: this adapter creates one fresh session per call,
    commits only after the service succeeds, rolls back on every
    exception, and always closes the session. It returns record
    IDs, never ORM objects. The event service stays unchanged and
    never commits.
    """

    def __init__(self, session_factory):
        self._session_factory = session_factory

    def persist(self, monitoring_session_id, records):
        from api.services.monitoring_event_service import (
            MonitoringEventService,
        )

        session = self._session_factory()
        try:
            service = MonitoringEventService()
            events = service.create_events(
                session,
                monitoring_session_id,
                [record.to_dict() for record in records],
            )
            # Read IDs after flush but before commit, so a late
            # attribute error cannot look like a failed commit.
            event_ids = [str(event.id) for event in events]
            session.commit()
            return event_ids
        except Exception:
            try:
                session.rollback()
            except Exception:
                try:
                    print(
                        "[MONITOR] Cleanup step failed: "
                        "session.rollback"
                    )
                except Exception:
                    pass
            raise
        finally:
            try:
                session.close()
            except Exception:
                try:
                    print(
                        "[MONITOR] Cleanup step failed: "
                        "session.close"
                    )
                except Exception:
                    pass


def _is_transient_database_error(error):
    """Return True only for recognized transient database errors.

    Permanent failures (integrity errors, validation errors,
    cross-session IDs, missing monitoring sessions, programming
    bugs) return False and must never be treated as successful
    duplicates.
    """
    try:
        from sqlalchemy.exc import (
            OperationalError,
            InterfaceError,
            DBAPIError,
        )
    except Exception:  # pragma: no cover - sqlalchemy is required
        return False
    if isinstance(error, (OperationalError, InterfaceError)):
        return True
    if isinstance(error, DBAPIError):
        # DBAPIError covers subclasses such as IntegrityError and
        # programming errors; only connection-class failures are
        # transient. OperationalError (including connection loss
        # and deadlock at the DBAPI level) already returned True.
        orig = getattr(error, "orig", None)
        sqlstate = getattr(orig, "sqlstate", None) or getattr(
            orig, "pgcode", None) if orig is not None else None
        return sqlstate in {
            "40001",  # serialization failure
            "40P01",  # deadlock detected
            "08000", "08003", "08006", "08001", "08004",  # connection
            "57P03",  # cannot connect now
            "53300",  # too many connections
        }
    return False


class _DeadLetterStore:
    """Bounded store for batches that could not be delivered.

    Keeps no exception objects or tracebacks, only compact error
    text. When full, the newest failed batch is counted as
    dropped and a warning is printed. Older entries are never
    silently discarded.
    """

    def __init__(self, capacity):
        self._capacity = capacity
        self._lock = threading.Lock()
        self._entries = []  # list of (tuple(records), error_description)
        self._total_failed = 0
        self._dropped = 0

    def add(self, records, error):
        description = f"{type(error).__name__}: {error}"
        dropped = False
        with self._lock:
            self._total_failed += len(records)
            if len(self._entries) < self._capacity:
                self._entries.append((tuple(records), description))
            else:
                self._dropped += len(records)
                dropped = True
        if dropped:
            ids = ",".join(record.id for record in records)
            print(
                "[MONITOR] WARNING: worker dead-letter store is full; "
                f"failed batch could not be retained. ids={ids} "
                f"dropped_total={self.dropped_count}"
            )

    def snapshot(self):
        with self._lock:
            return [
                (list(records), description)
                for records, description in self._entries
            ]

    @property
    def retained_count(self):
        with self._lock:
            return sum(len(records) for records, _ in self._entries)

    @property
    def total_failed_count(self):
        with self._lock:
            return self._total_failed

    @property
    def dropped_count(self):
        with self._lock:
            return self._dropped


class SessionEventWorker:
    """Owns one engine, one queue, one delivery thread, one session id.

    Build order (enforced by ``__init__``): queue, then sink, then
    engine with that sink injected, then exclusive ownership. The
    engine's ``event_sink`` is never replaced afterwards.
    """

    def __init__(
        self,
        monitoring_session_id,
        adapter,
        engine_factory,
        worker_instance_id=None,
        worker_generation=0,
        status_reporter=None,
        failure_callback=None,
        queue_capacity=DEFAULT_QUEUE_CAPACITY,
        max_batch_size=DEFAULT_MAX_BATCH_SIZE,
        max_attempts=DEFAULT_MAX_ATTEMPTS,
        retry_delays=DEFAULT_RETRY_DELAYS,
        drain_timeout_seconds=DEFAULT_DRAIN_TIMEOUT_SECONDS,
        join_timeout_seconds=DEFAULT_JOIN_TIMEOUT_SECONDS,
        dead_letter_capacity=DEFAULT_DEAD_LETTER_CAPACITY,
    ):
        self._validate_positive_int(queue_capacity, "queue_capacity")
        self._validate_positive_int(max_batch_size, "max_batch_size")
        self._validate_positive_int(max_attempts, "max_attempts")
        self._validate_positive_int(
            dead_letter_capacity, "dead_letter_capacity", allow_zero=True)
        self._validate_non_negative_number(
            drain_timeout_seconds, "drain_timeout_seconds")
        self._validate_non_negative_number(
            join_timeout_seconds, "join_timeout_seconds")
        if isinstance(retry_delays, (str, bytes)):
            raise ValueError(
                "retry_delays must be an iterable of numbers, not text")
        try:
            delays = tuple(retry_delays)
        except TypeError:
            raise ValueError(
                "retry_delays must be an iterable of numbers") from None
        for delay in delays:
            self._validate_non_negative_number(delay, "retry delay")

        self.monitoring_session_id = monitoring_session_id
        self._adapter = adapter
        self.worker_instance_id = worker_instance_id
        self.worker_generation = int(worker_generation or 0)
        self._status_reporter = status_reporter
        self._failure_callback = failure_callback
        self._delivery_failed = False
        self.queue_capacity = queue_capacity
        self.max_batch_size = max_batch_size
        self.max_attempts = max_attempts
        self.retry_delays = delays
        self.drain_timeout_seconds = float(drain_timeout_seconds)
        self.join_timeout_seconds = float(join_timeout_seconds)

        # State and locks exist before the sink and engine so the
        # sink can reject emissions based on owner state.
        self._closed_engine = False
        self._state = WorkerState.CREATED
        self._state_lock = threading.Lock()
        self._frame_lock = threading.Lock()
        self._recovery_lock = threading.Lock()
        self._shutdown_lock = threading.Lock()
        self._delivery_thread = None
        self._delivery_thread_started = False
        self._stop_requested = threading.Event()
        self._cancel_requested = threading.Event()
        self._delivery_busy = threading.Event()
        self._shutdown_complete = False
        self._delivery_error = None
        self._frame_active = False
        self._dead = _DeadLetterStore(dead_letter_capacity)
        self._saved_ids = set()
        self._cancelled_batches = 0
        self._cancelled_records = 0
        self._saved_lock = threading.Lock()
        self._inflight_ids = set()
        self._inflight_lock = threading.Lock()

        # 1. Bounded FIFO queue. 2. Queue-backed sink. 3. Engine
        # built with that sink. 4. Exclusive worker ownership.
        self._queue = queue.Queue(maxsize=queue_capacity)
        self._sink = QueueBackedSink(
            self._queue, accepts=self._accepts_emissions)
        self.engine = engine_factory(self._sink)

    # -- validation helpers ------------------------------------------------

    @staticmethod
    def _validate_positive_int(value, name, allow_zero=False):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{name} must be an integer")
        if allow_zero and value < 0:
            raise ValueError(f"{name} must be zero or positive")
        if not allow_zero and value <= 0:
            raise ValueError(f"{name} must be positive")

    @staticmethod
    def _validate_non_negative_number(value, name):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{name} must be a number")
        if not math.isfinite(value):
            raise ValueError(f"{name} must be a finite number")
        if value < 0:
            raise ValueError(f"{name} must be zero or positive")

    # -- state --------------------------------------------------------------

    @property
    def state(self):
        with self._state_lock:
            return self._state

    def _set_state(self, state):
        with self._state_lock:
            self._state = state

    def _report_status(self, expected_statuses, new_status, **kwargs):
        reporter = self._status_reporter
        if not callable(reporter):
            return None
        try:
            return reporter(
                tuple(expected_statuses), new_status, **kwargs
            )
        except Exception as error:
            try:
                print(
                    "[MONITOR] Status synchronization failed. "
                    f"session={self.monitoring_session_id} "
                    f"error={type(error).__name__}: {error}"
                )
            except Exception:
                pass
            return None

    # -- lifecycle ----------------------------------------------------------

    def start(self):
        """Start the delivery thread. Callable once, from CREATED.

        The state change and thread start happen under the state
        lock, so stop() cannot complete between seeing RUNNING and
        the delivery thread existing. If start fails, the worker
        returns to CREATED with no thread.
        """
        with self._state_lock:
            if self._state is not WorkerState.CREATED:
                raise WorkerNotRunningError(
                    "worker can only be started once, from created state; "
                    f"current state is {self._state.value}"
                )
            thread = threading.Thread(
                target=self._delivery_loop,
                name=f"session-event-worker-{self.monitoring_session_id}",
                daemon=True,
            )
            self._delivery_thread = thread
            self._delivery_thread_started = False
            self._state = WorkerState.RUNNING
            try:
                thread.start()
            except BaseException:
                self._delivery_thread = None
                self._delivery_thread_started = False
                self._state = WorkerState.CREATED
                raise
            self._delivery_thread_started = True
        self._report_status(("connecting",), "calibrating")

    @property
    def sink(self):
        """The queue-backed sink injected into the engine."""
        return self._sink

    def _accepts_emissions(self):
        """Return True only while the worker still accepts records.

        Records are accepted while the delivery thread is alive and
        the worker is RUNNING or STOPPING, or in FAILED state only
        when an in-flight frame is still active after a stop
        timeout. Records are rejected before start and after
        shutdown or delivery failure, so the engine's K2 store can
        retain them instead of a dead queue taking them.
        """
        if self._stop_requested.is_set() or self._cancel_requested.is_set():
            return False
        with self._state_lock:
            state = self._state
            thread = self._delivery_thread
            started = self._delivery_thread_started
            frame_active = self._frame_active
        if not started or thread is None or not thread.is_alive():
            return False
        if state in (WorkerState.RUNNING, WorkerState.STOPPING):
            return True
        return state is WorkerState.FAILED and frame_active

    def submit_frame(self, frame):
        """Process one frame on the owning worker thread rules.

        Rejects before start and after stopping begins. Rejects a
        concurrent submission instead of queuing it. Never does
        database work; the sink only enqueues the record.
        """
        if self.state is not WorkerState.RUNNING:
            raise WorkerNotRunningError(
                "worker is not running; submissions are rejected "
                f"(state is {self.state.value})"
            )
        if not self._frame_lock.acquire(blocking=False):
            raise ConcurrentFrameSubmissionError(
                "a frame is already being processed by this worker"
            )
        try:
            # Re-check after taking the lock: stop() may have begun
            # while this call was entering.
            if self.state is not WorkerState.RUNNING:
                raise WorkerNotRunningError(
                    "worker stopped accepting frames while this "
                    "submission was starting"
                )
            with self._state_lock:
                self._frame_active = True
            try:
                process_started = time.perf_counter()
                result = self.engine.process_frame(frame)
                frame_metrics.record_duration(
                    "process_frame_seconds",
                    time.perf_counter() - process_started,
                )
                frame_metrics.increment("frames_processed")
                return result
            finally:
                with self._state_lock:
                    self._frame_active = False
        finally:
            self._frame_lock.release()

    def submit_audio(self, level):
        """Evaluate one audio loudness sample on the owning worker.

        Uses the same ownership rules as ``submit_frame``. Returns
        the list of recorded event types. Engines without audio
        support return an empty list.
        """
        if self.state is not WorkerState.RUNNING:
            raise WorkerNotRunningError(
                "worker is not running; submissions are rejected "
                f"(state is {self.state.value})"
            )
        process_audio = getattr(self.engine, "process_audio", None)
        if not callable(process_audio):
            return []
        if not self._frame_lock.acquire(blocking=False):
            raise ConcurrentFrameSubmissionError(
                "a frame or audio sample is already being processed "
                "by this worker"
            )
        try:
            if self.state is not WorkerState.RUNNING:
                raise WorkerNotRunningError(
                    "worker stopped accepting frames while this "
                    "submission was starting"
                )
            with self._state_lock:
                self._frame_active = True
            try:
                return process_audio(level)
            finally:
                with self._state_lock:
                    self._frame_active = False
        finally:
            self._frame_lock.release()

    # -- delivery -----------------------------------------------------------

    def _delivery_loop(self):
        try:
            self._run_delivery_loop()
        except Exception as error:
            # Unexpected ordinary failure outside a batch handler.
            self._record_delivery_failure(error, None)
        finally:
            if (
                not self._stop_requested.is_set()
                and self._delivery_failed
                and callable(self._failure_callback)
            ):
                try:
                    self._failure_callback(
                        {
                            "monitoring_session_id": (
                                self.monitoring_session_id
                            ),
                            "worker_instance_id": (
                                self.worker_instance_id
                            ),
                            "worker_generation": (
                                self.worker_generation
                            ),
                            "category": "unexpected_exit",
                        }
                    )
                except Exception:
                    pass

    def _run_delivery_loop(self):
        while True:
            if self._cancel_requested.is_set():
                return
            if self._stop_requested.is_set() and self._queue.empty():
                return
            try:
                first = self._queue.get(timeout=0.05)
            except queue.Empty:
                continue
            self._delivery_busy.set()
            batch = [first]
            try:
                while len(batch) < self.max_batch_size:
                    try:
                        batch.append(self._queue.get_nowait())
                    except queue.Empty:
                        break
                frame_metrics.set_gauge(
                    "event_queue_depth", self._queue.qsize())
                self._persist_with_retry(batch)
            except Exception as error:
                self._record_delivery_failure(error, batch)
                return
            finally:
                for _ in batch:
                    self._queue.task_done()
                self._delivery_busy.clear()

    def _record_delivery_failure(self, error, batch):
        """Record an unexpected delivery error and fail the worker."""
        description = f"{type(error).__name__}: {error}"
        with self._state_lock:
            self._delivery_error = description
            self._delivery_failed = True
        if batch:
            try:
                self._dead.add(batch, error)
            except Exception:
                try:
                    print(
                        "[MONITOR] WARNING: could not retain the "
                        "failed batch after an unexpected delivery error."
                    )
                except Exception:
                    pass
        try:
            ids = ",".join(record.id for record in batch) if batch else ""
            print(
                "[MONITOR] ERROR: delivery thread failed unexpectedly. "
                f"ids={ids} error={description}"
            )
        except Exception:
            pass
        with self._state_lock:
            if self._state in (
                WorkerState.CREATED,
                WorkerState.RUNNING,
                WorkerState.STOPPING,
            ):
                self._state = WorkerState.FAILED

    def _persist_with_retry(self, batch):
        with self._inflight_lock:
            self._inflight_ids.update(r.id for r in batch)
        try:
            return self._persist_with_retry_inner(batch)
        finally:
            with self._inflight_lock:
                for r in batch:
                    self._inflight_ids.discard(r.id)

    def _persist_with_retry_inner(self, batch):
        frame_metrics.record_batch_size(len(batch))
        attempts = 0
        while True:
            if self._cancel_requested.is_set():
                self._retain_cancelled_batch(batch)
                return
            attempts += 1
            try:
                persist_started = time.perf_counter()
                result = self._adapter.persist(
                    self.monitoring_session_id, batch)
                frame_metrics.record_duration(
                    "persistence_seconds",
                    time.perf_counter() - persist_started,
                )
            except Exception as error:
                if (
                    attempts < self.max_attempts
                    and _is_transient_database_error(error)
                ):
                    frame_metrics.increment("persistence_retries")
                    if self._cancel_requested.is_set():
                        self._retain_cancelled_batch(batch)
                        return
                    delay = self._retry_delay(attempts)
                    if delay > 0:
                        if self._cancel_requested.wait(timeout=delay):
                            self._retain_cancelled_batch(batch)
                            return
                    elif self._cancel_requested.is_set():
                        self._retain_cancelled_batch(batch)
                        return
                    continue
                frame_metrics.increment("persistence_failures")
                self._dead.add(batch, error)
                print(
                    "[MONITOR] Structured event delivery failed "
                    f"permanently. ids="
                    f"{','.join(r.id for r in batch)} "
                    f"error={type(error).__name__}: {error}"
                )
                return
            self._record_saved(batch, result)
            return

    @staticmethod
    def _persisted_ids(batch, result):
        """Return the event IDs the adapter acknowledged as stored."""
        if isinstance(result, (list, tuple)) and result:
            return [str(event_id) for event_id in result]
        return [record.id for record in batch]

    def _record_saved(self, batch, result):
        ids = self._persisted_ids(batch, result)
        with self._saved_lock:
            self._saved_ids.update(ids)

    def _retain_cancelled_batch(self, batch):
        """Dead-letter a batch because shutdown cancelled delivery."""
        with self._saved_lock:
            self._cancelled_batches += 1
            self._cancelled_records += len(batch)
        error = _DeliveryCancelled("delivery cancelled during shutdown")
        self._dead.add(batch, error)
        print(
            "[MONITOR] Structured event delivery cancelled during "
            f"shutdown. ids={','.join(r.id for r in batch)} "
            f"error={type(error).__name__}: {error}"
        )

    def _retry_delay(self, attempts_done):
        if not self.retry_delays:
            return 0.0
        index = min(attempts_done - 1, len(self.retry_delays) - 1)
        return float(self.retry_delays[index])

    # -- K2 recovery ----------------------------------------------------------

    def recover_engine_failures(self):
        """Re-enqueue records this engine's K2 store still holds.

        Allowed only in RUNNING state. Before start, during
        STOPPING, and after shutdown the call returns an empty list
        and leaves the K2 store unchanged. Snapshot only this
        worker's own engine. A record is acknowledged in the K2
        store only after its non-blocking queue insertion succeeds.
        Failures stay in K2. Concurrent recovery calls are excluded;
        a second caller gets an empty result instead of racing the
        first.

        Ordering: recovered records are appended to the tail of the
        FIFO delivery queue. They can therefore be persisted after
        newer records that were already queued. Persisted order is
        delivery order, not chronological order. Each record keeps
        its original ``occurred_at`` value, so consumers that need
        chronological order sort by that field. No queue reordering
        is performed.
        """
        if not self._recovery_lock.acquire(blocking=False):
            return []
        try:
            if not self._shutdown_lock.acquire(blocking=False):
                return []
            try:
                with self._state_lock:
                    if self._state is not WorkerState.RUNNING:
                        return []
                failures = self.engine.snapshot_sink_failures()
                recovered = []
                for failure in failures:
                    record = failure.record
                    if record is None:
                        continue
                    with self._state_lock:
                        if self._state is not WorkerState.RUNNING:
                            break
                    try:
                        self._queue.put_nowait(record)
                    except queue.Full:
                        continue
                    self.engine.acknowledge_sink_failures([record])
                    recovered.append(record)
                return recovered
            finally:
                self._shutdown_lock.release()
        finally:
            self._recovery_lock.release()

    # -- reports --------------------------------------------------------------

    @property
    def saved_count(self):
        """Number of distinct event IDs acknowledged as persisted.

        Duplicate deliveries or retries of the same event ID do not
        increase this count. It means an adapter acknowledged the
        handoff, not that the caller has read the row.
        """
        with self._saved_lock:
            return len(self._saved_ids)

    @property
    def cancelled_batch_count(self):
        with self._saved_lock:
            return self._cancelled_batches

    def dead_letter_snapshot(self):
        return self._dead.snapshot()

    @property
    def dead_letter_retained_count(self):
        return self._dead.retained_count

    @property
    def dead_letter_failed_count(self):
        return self._dead.total_failed_count

    @property
    def dead_letter_dropped_count(self):
        return self._dead.dropped_count

    def queued_count(self):
        return self._queue.qsize()

    def shutdown_report(self):
        """Counts for the caller. Never claims undelivered records
        are durable; they remain in bounded in-memory storage.

        ``delivery_thread_alive`` and ``shutdown_complete`` show
        whether shutdown fully finished. ``delivery_error`` is a
        compact unexpected-failure text. ``delivery_cancelled_batches``
        counts batches dead-lettered because shutdown cancelled a
        retry or prevented delivery.
        """
        with self._inflight_lock:
            in_flight = len(self._inflight_ids)
        with self._state_lock:
            state_value = self._state.value
            delivery_error = self._delivery_error
            shutdown_complete = self._shutdown_complete
            thread = self._delivery_thread
            thread_started = self._delivery_thread_started
            frame_active = self._frame_active
            closed_engine = self._closed_engine
        thread_alive = (
            thread_started and thread is not None and thread.is_alive())
        return {
            "state": state_value,
            "monitoring_session_id": str(self.monitoring_session_id),
            "queued": self._queue.qsize(),
            "in_flight": in_flight,
            "saved": self.saved_count,
            "dead_letter_retained": self._dead.retained_count,
            "dead_letter_failed": self._dead.total_failed_count,
            "dead_letter_dropped": self._dead.dropped_count,
            "engine_k2_retained": self.engine.retained_sink_failure_count,
            "engine_k2_dropped": self.engine.sink_failure_dropped_count,
            "engine_closed": closed_engine,
            "delivery_thread_alive": thread_alive,
            "frame_active": frame_active,
            "delivery_error": delivery_error,
            "shutdown_complete": shutdown_complete,
            "delivery_cancelled_batches": self.cancelled_batch_count,
        }

    def undelivered_record_ids(self):
        """Unique IDs still queued, in flight, in K2, or dead-lettered.

        Each source is read under its own lock. Duplicate IDs
        (for example a record visible in both the queue and K2
        during recovery) appear once.
        """
        ids = []
        seen = set()

        def add(event_id):
            if event_id not in seen:
                seen.add(event_id)
                ids.append(event_id)

        with self._inflight_lock:
            for event_id in sorted(self._inflight_ids):
                add(event_id)
        # Queue contents without consuming: bounded best effort.
        # queue.Queue has no public snapshot; read via its deque
        # under its internal mutex when available (CPython).
        mutex = getattr(self._queue, "mutex", None)
        if mutex is not None:
            with mutex:
                for record in list(self._queue.queue):
                    add(record.id)
        else:  # pragma: no cover - implementation fallback
            pass
        for failure in self.engine.snapshot_sink_failures():
            add(failure.record.id)
        for records, _ in self._dead.snapshot():
            for record in records:
                add(record.id)
        return ids

    # -- shutdown -------------------------------------------------------------

    def stop(self):
        """Graceful, idempotent shutdown serialized by one lock.

        Stops accepting new frames first. Waits a bounded time for
        any in-flight frame call, then lets the delivery thread
        drain the queue for at most ``drain_timeout_seconds``. If
        the drain window expires the shutdown cancellation signal
        wakes retries and stops new batches. The delivery thread is
        joined with a bounded timeout. The engine is closed only
        after no frame is active. If the frame or the delivery
        thread does not finish in time, the state is FAILED, the
        report says what is still active, and a later stop() call
        retries the remaining cleanup safely.
        """
        with self._shutdown_lock:
            return self._stop_serialized()

    def _stop_serialized(self):
        with self._state_lock:
            complete = self._shutdown_complete
            if not complete:
                self._state = WorkerState.STOPPING
                thread = (
                    self._delivery_thread
                    if self._delivery_thread_started else None)
        if complete:
            return self.shutdown_report()

        # Bound the wait for an in-flight frame. If the frame is
        # still active, keep the engine open and keep the delivery
        # consumer alive so the frame can still emit its record.
        frame_acquired = self._frame_lock.acquire(
            timeout=self.drain_timeout_seconds)
        if not frame_acquired:
            self._set_state(WorkerState.FAILED)
            print(
                "[MONITOR] WARNING: worker stop timed out waiting "
                "for the in-flight frame; engine is not closed."
            )
            return self.shutdown_report()

        try:
            # The frame is finished (or none was active). No new
            # frame can start because state is STOPPING. Allow the
            # consumer to exit once the queue is drained.
            self._stop_requested.set()
            if thread is not None:
                if self._cancel_requested.is_set():
                    thread.join(timeout=self.join_timeout_seconds)
                else:
                    deadline = time.monotonic() + self.drain_timeout_seconds
                    while True:
                        if (self._queue.empty()
                                and not self._delivery_busy.is_set()):
                            break
                        if time.monotonic() >= deadline:
                            break
                        time.sleep(0.005)
                    if not (self._queue.empty()
                            and not self._delivery_busy.is_set()):
                        self._cancel_requested.set()
                    thread.join(timeout=self.join_timeout_seconds)
                if thread.is_alive():
                    # Wake a retry wait, then give the thread one
                    # more bounded chance to exit.
                    self._cancel_requested.set()
                    thread.join(timeout=self.join_timeout_seconds)
            thread_alive = thread is not None and thread.is_alive()
            if not thread_alive:
                with self._state_lock:
                    self._shutdown_complete = True
            self._close_engine_once()
        finally:
            self._frame_lock.release()

        remaining = self.undelivered_record_ids()
        with self._state_lock:
            complete = self._shutdown_complete
            delivery_error = self._delivery_error
        with self._saved_lock:
            cancelled_records = self._cancelled_records
        # Cancelled batches and other undelivered records that remain
        # after a clean stop need later reconciliation; they do not by
        # themselves make the stop a failure. Only a timeout, an
        # unexpected delivery error, or a confirmed (non-cancelled)
        # delivery failure does.
        confirmed_dead_letter_failures = (
            self._dead.total_failed_count - cancelled_records
        )
        if confirmed_dead_letter_failures < 0:
            confirmed_dead_letter_failures = (
                self._dead.total_failed_count
            )
        had_failures = (
            not complete
            or delivery_error is not None
            or confirmed_dead_letter_failures > 0
            or self.engine.sink_failure_dropped_count > 0
        )
        final = WorkerState.FAILED if had_failures else WorkerState.STOPPED
        self._set_state(final)
        if final is WorkerState.FAILED:
            print(
                "[MONITOR] WARNING: worker stopped with undelivered "
                f"records. ids={','.join(remaining)}"
            )
        return self.shutdown_report()

    def _close_engine_once(self):
        with self._state_lock:
            if self._closed_engine:
                return
            self._closed_engine = True
        self.engine.close()


def build_session_worker(
    monitoring_session_id,
    adapter,
    *,
    worker_instance_id=None,
    worker_generation=0,
    status_reporter=None,
    failure_callback=None,
    event_logger=None,
    sink_failure_capacity=256,
    queue_capacity=DEFAULT_QUEUE_CAPACITY,
    max_batch_size=DEFAULT_MAX_BATCH_SIZE,
    max_attempts=DEFAULT_MAX_ATTEMPTS,
    retry_delays=DEFAULT_RETRY_DELAYS,
    drain_timeout_seconds=DEFAULT_DRAIN_TIMEOUT_SECONDS,
    join_timeout_seconds=DEFAULT_JOIN_TIMEOUT_SECONDS,
    dead_letter_capacity=DEFAULT_DEAD_LETTER_CAPACITY,
    **engine_kwargs,
):
    """Build a worker with the required construction order.

    Worker configuration options are explicit keyword arguments.
    Remaining keyword arguments go to MonitoringEngine. Creates
    the queue and sink inside the worker constructor by passing an
    engine factory that receives the sink. Desktop callers that
    pass no sink keep the old behavior; this helper is only for
    the online path.
    """
    from monitoring.monitoring_engine import MonitoringEngine

    def _factory(sink):
        return MonitoringEngine(
            event_logger=event_logger,
            event_sink=sink,
            sink_failure_capacity=sink_failure_capacity,
            **engine_kwargs,
        )

    return SessionEventWorker(
        monitoring_session_id=monitoring_session_id,
        adapter=adapter,
        engine_factory=_factory,
        worker_instance_id=worker_instance_id,
        worker_generation=worker_generation,
        status_reporter=status_reporter,
        failure_callback=failure_callback,
        queue_capacity=queue_capacity,
        max_batch_size=max_batch_size,
        max_attempts=max_attempts,
        retry_delays=retry_delays,
        drain_timeout_seconds=drain_timeout_seconds,
        join_timeout_seconds=join_timeout_seconds,
        dead_letter_capacity=dead_letter_capacity,
    )
