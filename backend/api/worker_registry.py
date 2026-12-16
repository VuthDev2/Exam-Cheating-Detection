"""Application-scoped registry for monitoring session workers.

The registry tracks worker objects by monitoring-session ID. It does
not own worker queue, persistence, or engine behavior; it only
coordinates registration, lookup, and shutdown.
"""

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

    def __init__(self):
        self._lock = threading.Lock()
        self._workers: dict[str, Any] = {}
        self._entries: dict[str, WorkerEntry] = {}
        self._reservations: set[str] = set()
        self._shutdown_failed: bool = False
        self._shutting_down: bool = False
        self._shutdown_complete: bool = False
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

    def begin_shutdown(self) -> None:
        """Mark the registry as shutting down.

        New reservations are rejected after this call. In-progress
        reservations and startups are handled by ``shutdown_all`` or
        by the startup path itself.
        """
        with self._lock:
            self._shutting_down = True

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
                f"worker for {monitoring_session_id} did not stop cleanly: {report}"
            )
        return report

    def stop_worker(self, *args, **kwargs):
        return self.stop(*args, **kwargs)

    def shutdown_all(
        self, timeout: float | None = None
    ) -> ShutdownResult:
        self.begin_shutdown()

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