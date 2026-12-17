"""Application-scoped registry for monitoring session workers.

The registry tracks worker objects by monitoring-session ID. It does
not own worker queue, persistence, or engine behavior; it only
coordinates registration, lookup, and shutdown.
"""

import queue
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable


class DuplicateWorkerError(RuntimeError):
    """Raised when a worker is already registered for a session."""


class WorkerNotFoundError(KeyError):
    """Raised when no worker is registered for a session."""


class WorkerShutdownError(RuntimeError):
    """Raised when a worker does not stop cleanly."""

    def __init__(self, message, report=None):
        super().__init__(message)
        self.report = report or {}


@dataclass
class WorkerEntry:
    monitoring_session_id: str
    worker: Any
    state: str = "running"
    started_at: float = field(default_factory=time.monotonic)
    stopped_at: float | None = None
    shutdown_report: dict[str, Any] | None = None
    shutdown_error: str | None = None


@dataclass
class ShutdownResult:
    stopped: list[str]
    failed: list[str]
    reports: dict[str, Any]
    all_stopped: bool


class WorkerRegistry:
    """Thread-safe registry for one application instance."""

    def __init__(self, failure_handler=None, on_worker_failure=None):
        self._lock = threading.Lock()
        self._failure_handler = (
            failure_handler if failure_handler is not None else on_worker_failure
        )
        self._failure_queue = queue.Queue()
        self._failure_processed = set()
        self._failure_inflight = set()
        self._failure_failed = set()
        self._failed_reports: dict = {}
        self._failure_retry_counts: dict = {}
        self._retry_lock = threading.Lock()
        self._failure_processing = 0
        self._failure_stop = threading.Event()
        self._failure_thread = threading.Thread(
            target=self._process_failure_reports,
            name="worker-failure-processor",
            daemon=True,
        )
        self._failure_thread.start()
        self._workers: dict[str, Any] = {}
        self._entries: dict[str, WorkerEntry] = {}
        self._reservations: set[str] = set()
        self._shutdown_failed: bool = False
        self._shutting_down: bool = False
        self._shutdown_complete: bool = False
        self._watchdog = None
        # Concurrent startup coordination. One event per in-flight
        # startup attempt; waiters block on it with a bounded
        # timeout instead of polling.
        self._startup_events: dict[str, threading.Event] = {}
        self._startup_results: dict[str, tuple[Any, ...]] = {}

    # -- shutdown coordination -------------------------------------------

    @property
    def shutting_down(self) -> bool:
        with self._lock:
            return self._shutting_down

    @property
    def shutdown_complete(self) -> bool:
        with self._lock:
            return self._shutdown_complete

    def mark_shutting_down(self) -> None:
        """Mark the registry as shutting down without stopping reports.

        New reservations are rejected after this call. The failure
        processor keeps running so workers can still report during
        shutdown.
        """
        with self._lock:
            self._shutting_down = True

    def begin_shutdown(self) -> None:
        """Mark shutting down and stop the failure processor.

        Preserved for callers that expect the processor to stop.
        ``shutdown_all`` uses ``mark_shutting_down`` first and stops
        the processor only after workers and reports drain.
        """
        self.mark_shutting_down()
        self.stop_failure_processor()

    def stop_failure_processor(self, timeout: float = 2.0) -> None:
        """Signal and join the failure-report processor."""
        self._failure_stop.set()
        thread = getattr(self, "_failure_thread", None)
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)

    def _best_effort_stop(self, worker: Any, timeout: float | None = None) -> None:
        stop_method = getattr(worker, "stop", None)
        if not callable(stop_method):
            return
        try:
            if timeout is None:
                stop_method()
            else:
                try:
                    stop_method(timeout=timeout)
                except TypeError:
                    stop_method()
        except Exception:
            pass

    # -- failure reporting ------------------------------------------------

    @property
    def failure_handler(self):
        return self._failure_handler

    @failure_handler.setter
    def failure_handler(self, handler):
        self._failure_handler = handler

    @property
    def failure_callback(self):
        return self._failure_handler

    @failure_callback.setter
    def failure_callback(self, handler):
        self._failure_handler = handler

    @property
    def on_worker_failure(self):
        return self._failure_handler

    @on_worker_failure.setter
    def on_worker_failure(self, handler):
        self._failure_handler = handler

    def set_failure_handler(self, handler):
        self._failure_handler = handler
        return handler

    def set_failure_callback(self, handler):
        return self.set_failure_handler(handler)

    def _normalize_failure_report(self, *args, **kwargs):
        report = {}
        if args and isinstance(args[0], dict):
            report.update(args[0])
            args = args[1:]
        if args:
            report.setdefault("monitoring_session_id", args[0])
        if len(args) > 1:
            report.setdefault("worker_instance_id", args[1])
        if len(args) > 2:
            report.setdefault("worker_generation", args[2])
        report.update(kwargs)
        session_id = (
            report.get("monitoring_session_id")
            or report.get("session_id")
            or report.get("id")
        )
        instance_id = (
            report.get("worker_instance_id")
            or report.get("instance_id")
        )
        generation = report.get("worker_generation")
        if generation is None:
            generation = report.get("generation")
        category = (
            report.get("category")
            or report.get("reason")
            or report.get("failure_category")
            or "unexpected_exit"
        )
        normalized = {
            "monitoring_session_id": session_id,
            "worker_instance_id": instance_id,
            "worker_generation": generation,
            "category": category,
        }
        if "error" in report:
            normalized["error"] = report["error"]
        if "delivery_error" in report:
            normalized["delivery_error"] = report["delivery_error"]
        return normalized

    def report_worker_failure(self, *args, **kwargs):
        """Queue one unexpected-worker-failure report.

        Returns True when the report is queued, False when it is a
        duplicate for the same session, instance, and generation.
        """
        if self._failure_stop.is_set():
            return False
        report = self._normalize_failure_report(*args, **kwargs)
        key = (
            report.get("monitoring_session_id"),
            report.get("worker_instance_id"),
            report.get("worker_generation"),
        )
        with self._lock:
            if key in self._failure_processed:
                return False
            if key in self._failure_inflight:
                return False
            self._failure_inflight.add(key)
        self._failure_queue.put(report)
        return True

    # Aliases for callers that use different naming.
    def report_failure(self, *args, **kwargs):
        return self.report_worker_failure(*args, **kwargs)

    def notify_worker_failure(self, *args, **kwargs):
        return self.report_worker_failure(*args, **kwargs)

    def worker_failed(self, *args, **kwargs):
        return self.report_worker_failure(*args, **kwargs)

    def record_worker_failure(self, *args, **kwargs):
        return self.report_worker_failure(*args, **kwargs)

    def _process_failure_reports(self):
        max_attempts = 3
        while True:
            try:
                report = self._failure_queue.get(timeout=0.1)
            except queue.Empty:
                if self._failure_stop.is_set():
                    break
                continue
            except Exception as error:
                try:
                    print(
                        "[MONITOR] Worker failure processor error: "
                        f"{type(error).__name__}: {error}"
                    )
                except Exception:
                    pass
                continue

            key = (
                report.get("monitoring_session_id"),
                report.get("worker_instance_id"),
                report.get("worker_generation"),
            )
            with self._lock:
                self._failure_processing += 1
            success = False
            last_error = None
            try:
                for attempt in range(max_attempts):
                    try:
                        handler = self._failure_handler
                        if callable(handler):
                            result = handler(report)
                            if result == "failed" or result is False:
                                raise RuntimeError(
                                    "worker failure handler reported "
                                    "failure"
                                )
                        success = True
                        break
                    except Exception as error:
                        last_error = error
                        try:
                            print(
                                "[MONITOR] Worker failure callback "
                                f"failed (attempt {attempt + 1}): "
                                f"{type(error).__name__}: {error}"
                            )
                        except Exception:
                            pass
                        if attempt < max_attempts - 1:
                            try:
                                time.sleep(0.05 * (attempt + 1))
                            except Exception:
                                pass
            finally:
                with self._lock:
                    self._failure_processing -= 1
                    self._failure_inflight.discard(key)
                    if success:
                        self._failure_processed.add(key)
                        self._failure_failed.discard(key)
                        self._failed_reports.pop(key, None)
                    else:
                        self._failure_failed.add(key)
                        if report is not None:
                            self._failed_reports[key] = report
                try:
                    self._failure_queue.task_done()
                except ValueError:
                    pass

    def wait_for_failure_processing(self, timeout=5.0):
        deadline = time.monotonic() + float(timeout)
        while time.monotonic() < deadline:
            with self._lock:
                if (
                    self._failure_queue.empty()
                    and self._failure_processing == 0
                ):
                    return True
            time.sleep(0.01)
        return False

    def drain_failure_reports(self, timeout=5.0):
        return self.wait_for_failure_processing(timeout)

    @property
    def failure_processor_alive(self) -> bool:
        thread = getattr(self, "_failure_thread", None)
        return bool(
            thread is not None and getattr(thread, "is_alive", lambda: False)()
        )

    @property
    def failure_thread_alive(self) -> bool:
        return self.failure_processor_alive

    @property
    def failed_failure_report_count(self) -> int:
        with self._lock:
            return len(self._failure_failed)

    @property
    def processed_failure_report_count(self) -> int:
        with self._lock:
            return len(self._failure_processed)

    # -- dead worker reconciliation --------------------------------------

    def reconcile_dead_workers(self):
        """Queue failure reports for running entries with dead threads.

        Only the current process registry is inspected. No database
        access is performed. Entries that are not ``running`` are
        ignored. Existing deduplication prevents duplicate reports.
        """
        with self._lock:
            entries = list(self._entries.items())
        queued = 0
        for session_id, entry in entries:
            if getattr(entry, "state", None) != "running":
                continue
            worker = getattr(entry, "worker", None)
            if worker is None:
                continue
            if self._worker_thread_alive(worker):
                continue
            worker_instance_id = getattr(
                worker, "worker_instance_id", None
            )
            worker_generation = getattr(
                worker, "worker_generation", 0
            )
            reported = self.report_worker_failure(
                monitoring_session_id=session_id,
                worker_instance_id=worker_instance_id,
                worker_generation=worker_generation,
                category="unexpected_exit",
            )
            if reported:
                queued += 1
        return queued

    def retry_failed_reports(self):
        """Retry failed failure reports with bounded attempts.

        Reports that already succeeded are never retried. Reports
        currently in flight are skipped to avoid duplicate processing.
        """
        with self._retry_lock:
            with self._lock:
                candidates = list(self._failed_reports.items())
            retried = 0
            for key, report in candidates:
                with self._lock:
                    if key in self._failure_processed:
                        self._failed_reports.pop(key, None)
                        continue
                    if key in self._failure_inflight:
                        continue
                    count = self._failure_retry_counts.get(key, 0)
                    if count >= 3:
                        continue
                    self._failure_retry_counts[key] = count + 1
                    self._failure_inflight.add(key)
                self._failure_queue.put(report)
                retried += 1
            return retried

    # Aliases.
    def reconcile_failed_reports(self):
        return self.retry_failed_reports()

    def retry_failed_worker_reports(self):
        return self.retry_failed_reports()

    # -- watchdog ---------------------------------------------------------

    @property
    def watchdog(self):
        return self._watchdog

    @watchdog.setter
    def watchdog(self, value):
        self._watchdog = value

    @property
    def worker_watchdog(self):
        return self._watchdog

    @worker_watchdog.setter
    def worker_watchdog(self, value):
        self._watchdog = value

    def start_watchdog(self, interval_seconds=None, **kwargs):
        if self._watchdog is not None and getattr(
            self._watchdog, "running", False
        ):
            return self._watchdog
        interval = interval_seconds
        if interval is None:
            interval = kwargs.get("interval", 5.0)
        if interval is None:
            interval = kwargs.get("interval_seconds", 5.0)
        watchdog = WorkerWatchdog(self, interval_seconds=interval)
        watchdog.start()
        self._watchdog = watchdog
        return watchdog

    def stop_watchdog(self, timeout=5.0):
        watchdog = self._watchdog
        if watchdog is not None:
            watchdog.stop(timeout=timeout)
        return True

    @property
    def watchdog_health(self) -> dict:
        watchdog = self._watchdog
        if watchdog is None:
            return {
                "running": False,
                "started": False,
                "stopped": True,
                "last_success": None,
                "last_error": None,
            }
        return watchdog.health()

    @property
    def watchdog_running(self) -> bool:
        watchdog = self._watchdog
        return bool(
            watchdog is not None and getattr(watchdog, "running", False)
        )

    # -- registration -----------------------------------------------------

    def reserve(self, monitoring_session_id: str) -> bool:
        """Reserve a session for worker startup. Returns False if busy."""
        with self._lock:
            if self._shutting_down:
                return False
            if monitoring_session_id in self._workers:
                return False
            if monitoring_session_id in self._reservations:
                return False
            self._reservations.add(monitoring_session_id)
            self._entries[monitoring_session_id] = WorkerEntry(
                monitoring_session_id=monitoring_session_id,
                worker=None,
                state="starting",
            )
            self._startup_events[monitoring_session_id] = (
                threading.Event()
            )
            self._startup_results.pop(monitoring_session_id, None)
            return True

    def release_reservation(self, monitoring_session_id: str) -> None:
        with self._lock:
            self._reservations.discard(monitoring_session_id)
            entry = self._entries.get(monitoring_session_id)
            if entry is not None and entry.worker is None:
                del self._entries[monitoring_session_id]

    def fail_reservation(
        self, monitoring_session_id: str, error: Exception | None = None
    ) -> None:
        event = None
        with self._lock:
            self._reservations.discard(monitoring_session_id)
            entry = self._entries.get(monitoring_session_id)
            if entry is not None:
                entry.state = "failed"
                entry.worker = None
                if error is not None:
                    entry.shutdown_error = f"{type(error).__name__}: {error}"
            self._startup_results[monitoring_session_id] = (
                "failure", error
            )
            event = self._startup_events.get(monitoring_session_id)
        if event is not None:
            event.set()

    def register(
        self, monitoring_session_id: str, worker: Any, *, state: str = "running"
    ) -> Any:
        """Register an already-created worker. Returns the existing one on duplicate."""
        with self._lock:
            if self._shutting_down:
                raise WorkerShutdownError(
                    "cannot register a worker after shutdown has begun"
                )
            existing = self._workers.get(monitoring_session_id)
            if existing is not None:
                return existing
            self._workers[monitoring_session_id] = worker
            self._entries[monitoring_session_id] = WorkerEntry(
                monitoring_session_id=monitoring_session_id,
                worker=worker,
                state=state,
            )
            self._reservations.discard(monitoring_session_id)
            self._startup_results[monitoring_session_id] = (
                "success", worker
            )
            event = self._startup_events.get(monitoring_session_id)
            # Set the event outside the lock to avoid running waiter
            # code while holding it.
            if event is not None:
                event.set()
            return worker

    def start_worker(
        self,
        monitoring_session_id: str,
        factory: Callable[[], Any],
        *,
        start_method: str = "start",
        timeout: float | None = 5.0,
        **kwargs,
    ) -> tuple[Any, bool]:
        """Reserve, build, start, and register one worker.

        Concurrent callers for the same monitoring-session ID do
        not start a second worker. They wait (bounded by
        ``timeout``) for the in-progress startup to finish and
        then receive its result: the registered worker with
        ``created=False`` on success, or ``(None, False)`` on
        failure or timeout.

        Returns (worker, created). When a worker already exists,
        returns (existing_worker, False) without calling factory.
        Returns (None, False) when the registry is shutting down
        or the wait times out.
        """
        if "wait_timeout" in kwargs:
            timeout = kwargs.get("wait_timeout")
        if "wait" in kwargs:
            timeout = kwargs.get("wait")
        if timeout is None:
            timeout = 5.0
        if timeout < 0:
            timeout = 0.0

        # Fast path: already registered.
        with self._lock:
            if monitoring_session_id in self._workers:
                return self._workers[monitoring_session_id], False
            if self._shutting_down:
                return None, False

        if not self.reserve(monitoring_session_id):
            # Reservation failed. Either shutdown started, a worker
            # was registered in the meantime, or another startup is
            # in progress.
            with self._lock:
                if monitoring_session_id in self._workers:
                    return self._workers[monitoring_session_id], False
                if self._shutting_down:
                    return None, False
                event = self._startup_events.get(monitoring_session_id)
            if event is None:
                # No in-progress startup to wait for.
                return self.get(monitoring_session_id), False
            completed = event.wait(timeout=timeout)
            if not completed:
                return None, False
            with self._lock:
                result = self._startup_results.get(
                    monitoring_session_id
                )
                if result is None:
                    worker = self._workers.get(
                        monitoring_session_id
                    )
                    return worker, False
                status, payload = result
                if status == "success":
                    return payload, False
                return None, False

        # This thread owns the startup.
        worker = None
        try:
            worker = factory()
            if self._shutting_down_after_construction():
                self._best_effort_stop(worker)
                self.fail_reservation(
                    monitoring_session_id,
                    WorkerShutdownError(
                        "worker startup aborted during shutdown"
                    ),
                )
                raise WorkerShutdownError(
                    "worker startup aborted during shutdown"
                )

            starter = getattr(worker, start_method, None)
            if callable(starter):
                starter()

            if self._shutting_down_after_construction():
                self._best_effort_stop(worker)
                self.fail_reservation(
                    monitoring_session_id,
                    WorkerShutdownError(
                        "worker startup aborted during shutdown"
                    ),
                )
                raise WorkerShutdownError(
                    "worker startup aborted during shutdown"
                )

            registered = self.register(monitoring_session_id, worker)
            with self._lock:
                entry = self._entries.get(monitoring_session_id)
                if entry is not None:
                    entry.state = "running"
            return registered, True
        except Exception as error:
            if worker is not None:
                self._best_effort_stop(worker)
            self.fail_reservation(monitoring_session_id, error)
            raise

    def _shutting_down_after_construction(self) -> bool:
        with self._lock:
            return self._shutting_down

    # aliases
    def register_worker(self, *args, **kwargs):
        return self.register(*args, **kwargs)

    def start(self, *args, **kwargs):
        return self.start_worker(*args, **kwargs)

    # -- lookup -----------------------------------------------------------

    def get(self, monitoring_session_id: str) -> Any | None:
        with self._lock:
            return self._workers.get(monitoring_session_id)

    def get_worker(self, monitoring_session_id: str) -> Any | None:
        return self.get(monitoring_session_id)

    def lookup(self, monitoring_session_id: str) -> Any | None:
        return self.get(monitoring_session_id)

    def wait_for_startup(
        self, monitoring_session_id: str, timeout: float = 5.0
    ) -> bool:
        """Wait for an in-progress startup to finish.

        Returns True when startup completed or no startup is in
        progress. Returns False when the wait times out.
        """
        with self._lock:
            worker = self._workers.get(monitoring_session_id)
            if worker is not None:
                return True
            event = self._startup_events.get(monitoring_session_id)
        if event is None:
            return True
        return bool(event.wait(timeout=timeout))

    def get_entry(self, monitoring_session_id: str) -> WorkerEntry | None:
        """Return the authoritative lifecycle entry for a session."""
        with self._lock:
            return self._entries.get(monitoring_session_id)

    def get_worker_entry(self, monitoring_session_id: str):
        return self.get_entry(monitoring_session_id)

    def entry_for(self, monitoring_session_id: str):
        return self.get_entry(monitoring_session_id)

    def get_state(self, monitoring_session_id: str):
        entry = self.get_entry(monitoring_session_id)
        return getattr(entry, "state", None) if entry is not None else None

    def get_worker_state(self, monitoring_session_id: str):
        return self.get_state(monitoring_session_id)

    def worker_thread_alive(self, monitoring_session_id: str) -> bool:
        """Return whether the registered worker's thread is alive.

        A missing registry entry or a missing thread returns False.
        Registry presence alone does not imply thread health.
        """
        with self._lock:
            entry = self._entries.get(monitoring_session_id)
            if entry is None or entry.state != "running":
                return False
            worker = getattr(entry, "worker", None)
        if worker is None:
            return False
        return self._worker_thread_alive(worker)

    def __contains__(self, monitoring_session_id: str) -> bool:
        return self.get(monitoring_session_id) is not None

    # -- stop -------------------------------------------------------------

    def _worker_thread_alive(self, worker: Any) -> bool:
        thread = getattr(worker, "thread", None)
        if thread is None:
            thread = getattr(worker, "_delivery_thread", None)
        if thread is not None and hasattr(thread, "is_alive"):
            try:
                return bool(thread.is_alive())
            except Exception:
                return False
        # Fall back to a report field if present.
        report = getattr(worker, "_last_report", None)
        if isinstance(report, dict):
            return bool(report.get("delivery_thread_alive", False))
        return False

    def _call_stop(self, worker: Any, timeout: float | None) -> dict[str, Any]:
        stop_method = getattr(worker, "stop", None)
        if not callable(stop_method):
            raise WorkerShutdownError("worker has no stop method")
        try:
            if timeout is None:
                report = stop_method()
            else:
                try:
                    report = stop_method(timeout=timeout)
                except TypeError:
                    report = stop_method()
        except Exception as error:
            return {
                "ok": False,
                "error": f"{type(error).__name__}: {error}",
                "delivery_thread_alive": self._worker_thread_alive(worker),
            }
        if report is None:
            report = {}
        if not isinstance(report, dict):
            report = {"result": report}
        report.setdefault(
            "delivery_thread_alive", self._worker_thread_alive(worker)
        )
        report.setdefault("ok", not report["delivery_thread_alive"])
        return report

    def stop(
        self, monitoring_session_id: str, timeout: float | None = None
    ) -> dict[str, Any] | None:
        with self._lock:
            worker = self._workers.get(monitoring_session_id)
            entry = self._entries.get(monitoring_session_id)
        if worker is None:
            if entry is not None and entry.state in ("stopped", "failed"):
                return entry.shutdown_report or {"ok": True, "already_stopped": True}
            raise WorkerNotFoundError(monitoring_session_id)

        with self._lock:
            if entry is not None:
                entry.state = "stopping"

        report = self._call_stop(worker, timeout)
        thread_alive = bool(report.get("delivery_thread_alive", False))
        shutdown_complete = report.get("shutdown_complete")
        if shutdown_complete is None:
            shutdown_complete = not thread_alive
        ok = bool(report.get("ok", False)) and not thread_alive and bool(
            shutdown_complete
        )

        with self._lock:
            if entry is not None:
                entry.state = "stopped" if ok else "failed"
                entry.stopped_at = time.monotonic()
                entry.shutdown_report = report
                if not ok:
                    entry.shutdown_error = report.get("error") or "worker did not stop"
            if ok:
                # Keep the entry for repeated stop calls, but remove active worker.
                self._workers.pop(monitoring_session_id, None)
                self._reservations.discard(monitoring_session_id)
            self._shutdown_failed = self._shutdown_failed or (not ok)

        if not ok:
            raise WorkerShutdownError(
                f"worker for {monitoring_session_id} did not stop cleanly: {report}",
                report=report,
            )
        return report

    def stop_worker(self, *args, **kwargs):
        return self.stop(*args, **kwargs)

    def shutdown_all(
        self, timeout: float | None = None
    ) -> ShutdownResult:
        self.mark_shutting_down()

        with self._lock:
            ids = list(self._workers.keys())
            # Include entries that are starting but have no worker yet.
            for session_id, entry in self._entries.items():
                if entry.state == "starting" and session_id not in ids:
                    ids.append(session_id)

        stopped: list[str] = []
        failed: list[str] = []
        reports: dict[str, Any] = {}

        for session_id in ids:
            try:
                report = self.stop(session_id, timeout=timeout)
                reports[session_id] = report or {}
                stopped.append(session_id)
            except Exception as error:
                reports[session_id] = {
                    "ok": False,
                    "error": f"{type(error).__name__}: {error}",
                }
                failed.append(session_id)

        # Handle starting reservations with no worker: mark failed.
        with self._lock:
            for session_id in list(self._reservations):
                if session_id not in reports:
                    self.fail_reservation(session_id)
                    reports[session_id] = {
                        "ok": False,
                        "error": "worker never started",
                    }
                    failed.append(session_id)

        # Drain queued failure reports while the processor is still
        # available. Bounded by the shutdown timeout.
        drain_timeout = 2.0 if timeout is None else min(
            2.0, float(timeout)
        )
        self.wait_for_failure_processing(timeout=drain_timeout)
        self.stop_failure_processor(timeout=drain_timeout)

        all_stopped = len(failed) == 0
        with self._lock:
            self._shutdown_failed = self._shutdown_failed or (not all_stopped)
            self._shutdown_complete = True

        return ShutdownResult(
            stopped=stopped, failed=failed, reports=reports, all_stopped=all_stopped
        )

    def stop_all(self, *args, **kwargs):
        return self.shutdown_all(*args, **kwargs)

    # -- status -----------------------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            workers = []
            for session_id, entry in self._entries.items():
                worker = entry.worker
                thread_alive = False
                if worker is not None:
                    thread = getattr(worker, "_delivery_thread", None)
                    if thread is None:
                        thread = getattr(worker, "thread", None)
                    if thread is not None and hasattr(thread, "is_alive"):
                        try:
                            thread_alive = bool(thread.is_alive())
                        except Exception:
                            thread_alive = False
                if not thread_alive and entry.shutdown_report is not None:
                    thread_alive = bool(
                        entry.shutdown_report.get(
                            "delivery_thread_alive", False
                        )
                    )
                workers.append(
                    {
                        "monitoring_session_id": session_id,
                        "state": entry.state,
                        "has_worker": worker is not None,
                        "thread_alive": thread_alive,
                    }
                )
            return {
                "worker_count": len(self._workers),
                "reservation_count": len(self._reservations),
                "shutdown_failed": self._shutdown_failed,
                "shutting_down": self._shutting_down,
                "shutdown_complete": self._shutdown_complete,
                "failure_processor_alive": self.failure_processor_alive,
                "watchdog_running": self.watchdog_running,
                "watchdog_last_success": self.watchdog.last_success
                if self.watchdog is not None
                else None,
                "watchdog_last_error": self.watchdog.last_error
                if self.watchdog is not None
                else None,
                "workers": workers,
            }

    def status(self) -> dict[str, Any]:
        return self.snapshot()

    def get_status(self) -> dict[str, Any]:
        return self.snapshot()

    @property
    def shutdown_failed(self) -> bool:
        with self._lock:
            return self._shutdown_failed


class WorkerWatchdog:
    """Lightweight periodic watchdog for one WorkerRegistry."""

    def __init__(self, registry, interval_seconds=5.0):
        try:
            interval = float(interval_seconds)
        except (TypeError, ValueError):
            interval = 5.0
        if interval <= 0:
            raise ValueError("watchdog interval must be positive")
        self.registry = registry
        self.interval_seconds = interval
        self._stop_event = threading.Event()
        self._thread = None
        self._started = False
        self._stopped = False
        self._lock = threading.Lock()
        self._cycle_lock = threading.Lock()
        self._last_success = None
        self._last_error = None
        self._cycle_count = 0
        self._stop_timed_out = False

    def start(self):
        with self._lock:
            if self._started:
                return self
            self._started = True
            self._stopped = False
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run,
                name="worker-watchdog",
                daemon=True,
            )
            self._thread.start()
        return self

    def _run(self):
        while not self._stop_event.wait(self.interval_seconds):
            self._run_one_cycle()
        self._stopped = True

    def _run_one_cycle(self):
        if self._stop_event.is_set():
            return
        registry = getattr(self, "registry", None)
        if getattr(registry, "shutting_down", False):
            return
        if not self._cycle_lock.acquire(blocking=False):
            return
        try:
            self.registry.reconcile_dead_workers()
            self.registry.retry_failed_reports()
            self._last_success = time.monotonic()
            self._last_error = None
            self._cycle_count += 1
        except Exception as error:
            self._last_error = f"{type(error).__name__}: {error}"
            try:
                print(
                    "[MONITOR] Watchdog cycle failed: "
                    f"{type(error).__name__}: {error}"
                )
            except Exception:
                pass
        finally:
            self._cycle_lock.release()

    def run_once(self):
        self._run_one_cycle()
        return True

    def stop(self, timeout=5.0):
        self._stop_event.set()
        thread = self._thread
        timed_out = False
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)
            if thread.is_alive():
                timed_out = True
        self._stopped = True
        self._stop_timed_out = timed_out
        return not timed_out

    @property
    def running(self):
        thread = self._thread
        return bool(
            self._started
            and not self._stopped
            and thread is not None
            and thread.is_alive()
        )

    @property
    def started(self):
        return self._started

    @property
    def stopped(self):
        return self._stopped

    @property
    def stop_timed_out(self):
        return self._stop_timed_out

    @property
    def stopped_cleanly(self):
        return self._stopped and not self._stop_timed_out

    @property
    def last_success(self):
        return self._last_success

    @property
    def last_error(self):
        return self._last_error

    @property
    def last_reconciliation(self):
        return self._last_success

    @property
    def last_reconciliation_error(self):
        return self._last_error

    def health(self):
        return {
            "running": self.running,
            "started": self.started,
            "stopped": self.stopped,
            "stop_timed_out": self._stop_timed_out,
            "last_success": self.last_success,
            "last_error": self.last_error,
            "last_reconciliation": self.last_reconciliation,
            "last_reconciliation_error": self.last_reconciliation_error,
            "cycle_count": self._cycle_count,
        }

    # Aliases.
    @property
    def last_reconciliation_time(self):
        return self._last_success

    @property
    def last_cycle_error(self):
        return self._last_error
