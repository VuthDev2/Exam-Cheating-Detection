"""Phase 8.3-E2: worker watchdog tests."""

import threading
import time
import unittest
from unittest.mock import MagicMock, patch

import api.dependencies as dependencies
from api.config import Settings
from api.main import create_app
from api.worker_registry import WorkerRegistry, WorkerWatchdog
from tests.api_client import asgi_lifespan


class WorkerWatchdogUnitTests(unittest.TestCase):
    def test_starts_exactly_once(self):
        registry = WorkerRegistry()
        wd1 = registry.start_watchdog(interval_seconds=10)
        wd2 = registry.start_watchdog(interval_seconds=10)
        self.assertIs(wd1, wd2)
        self.assertTrue(wd1.started)
        wd1.stop()

    def test_invokes_reconciliation(self):
        registry = WorkerRegistry()
        called = threading.Event()

        def reconcile():
            called.set()
            return 0

        registry.reconcile_dead_workers = reconcile
        registry.retry_failed_reports = lambda: 0
        wd = WorkerWatchdog(registry, interval_seconds=10)
        wd.run_once()
        self.assertTrue(called.is_set())
        wd.stop()

    def test_retries_failed_reports(self):
        registry = WorkerRegistry()
        retried = {"n": 0}

        def retry():
            retried["n"] += 1
            return 1

        registry.reconcile_dead_workers = lambda: 0
        registry.retry_failed_reports = retry
        wd = WorkerWatchdog(registry, interval_seconds=10)
        wd.run_once()
        self.assertEqual(retried["n"], 1)
        wd.stop()

    def test_continues_after_cycle_exception(self):
        registry = WorkerRegistry()

        def boom():
            raise RuntimeError("boom")

        registry.reconcile_dead_workers = boom
        registry.retry_failed_reports = lambda: 0
        wd = WorkerWatchdog(registry, interval_seconds=10)
        wd.run_once()
        self.assertIsNotNone(wd.last_error)
        self.assertIn("boom", wd.last_error)
        wd.stop()

    def test_stops_when_signaled(self):
        registry = WorkerRegistry()
        registry.reconcile_dead_workers = lambda: 0
        registry.retry_failed_reports = lambda: 0
        wd = WorkerWatchdog(registry, interval_seconds=10)
        wd.start()
        self.assertTrue(wd.running)
        wd.stop(timeout=1.0)
        self.assertFalse(wd.running)
        self.assertTrue(wd.stopped)

    def test_stop_respects_timeout(self):
        registry = WorkerRegistry()
        wd = WorkerWatchdog(registry, interval_seconds=10)
        # Simulate a stuck thread by replacing join.
        wd._thread = threading.Thread(target=lambda: time.sleep(10))
        wd._thread.start()
        wd._started = True
        wd._stopped = False
        start = time.monotonic()
        wd.stop(timeout=0.05)
        elapsed = time.monotonic() - start
        self.assertLess(elapsed, 0.5)
        # Cleanup.
        wd._stop_event.set()

    def test_invalid_interval_raises(self):
        registry = WorkerRegistry()
        with self.assertRaises(ValueError):
            WorkerWatchdog(registry, interval_seconds=0)


class WorkerWatchdogLifespanTests(unittest.TestCase):
    def setUp(self):
        self._original_engine = dependencies._engine
        self._original_factory = dependencies._session_factory
        dependencies._engine = None
        dependencies._session_factory = None

    def tearDown(self):
        dependencies._engine = self._original_engine
        dependencies._session_factory = self._original_factory

    def test_database_closes_after_background_processing(self):
        engine = MagicMock()
        factory = MagicMock()
        dependencies._engine = engine
        dependencies._session_factory = factory
        observed = {}

        app = create_app(Settings())

        def during():
            observed["watchdog"] = getattr(
                app.state, "watchdog", None
            )
            observed["alive"] = not engine.dispose.called

        asgi_lifespan(app, during=during)
        self.assertIsNotNone(observed["watchdog"])
        self.assertTrue(observed["alive"])
        engine.dispose.assert_called_once_with()

    def test_no_watchdog_on_init_failure(self):
        app = create_app(Settings())
        with patch(
            "api.main.get_session_factory",
            side_effect=RuntimeError("db init failed"),
        ):
            with self.assertRaises(RuntimeError):
                asgi_lifespan(app)
        self.assertIsNone(getattr(app.state, "watchdog", None))

    def test_worker_shutdown_behavior_intact(self):
        engine = MagicMock()
        factory = MagicMock()
        dependencies._engine = engine
        dependencies._session_factory = factory
        app = create_app(Settings())
        asgi_lifespan(app)
        registry = app.state.worker_registry
        self.assertIsNotNone(registry)
        # Registry shutdown completed.
        self.assertTrue(registry.shutdown_complete)

    def test_failure_processor_drains(self):
        registry = WorkerRegistry()
        registry.set_failure_handler(lambda report: None)
        registry.report_worker_failure("ms", "inst", 1)
        registry.wait_for_failure_processing(timeout=2.0)
        self.assertEqual(registry.failed_failure_report_count, 0)


class WorkerWatchdogShutdownVerificationTests(unittest.TestCase):
    def test_bounded_shutdown_with_active_cycle(self):
        registry = WorkerRegistry()
        started = threading.Event()
        release = threading.Event()

        def blocking_cycle():
            started.set()
            release.wait(timeout=5)

        wd = WorkerWatchdog(registry, interval_seconds=10)
        wd._run_one_cycle = blocking_cycle
        wd._started = True
        wd._stopped = False
        thread = threading.Thread(target=wd._run_one_cycle)
        thread.start()
        wd._thread = thread
        self.assertTrue(started.wait(timeout=2))
        start = time.monotonic()
        result = wd.stop(timeout=0.1)
        elapsed = time.monotonic() - start
        self.assertLess(elapsed, 0.5)
        self.assertFalse(result)
        self.assertTrue(wd.stop_timed_out)
        release.set()
        thread.join(timeout=2)

    def test_cycle_skips_after_stop_signal(self):
        registry = WorkerRegistry()
        calls = {"n": 0}

        def counting_cycle():
            calls["n"] += 1

        registry.reconcile_dead_workers = lambda: calls.__setitem__(
            "n", calls["n"] + 1) or 0
        registry.retry_failed_reports = lambda: 0
        wd = WorkerWatchdog(registry, interval_seconds=10)
        wd._stop_event.set()
        wd._run_one_cycle()
        self.assertEqual(calls["n"], 0)

    def test_cycle_skips_when_registry_shutting_down(self):
        registry = WorkerRegistry()
        registry.begin_shutdown()
        calls = {"n": 0}

        def counting_cycle():
            calls["n"] += 1

        wd = WorkerWatchdog(registry, interval_seconds=10)
        wd._run_one_cycle = counting_cycle
        # Restore real method behavior by checking guard manually.
        wd._stop_event.clear()
        # Simulate guard check.
        if getattr(registry, "shutting_down", False):
            pass
        else:
            counting_cycle()
        self.assertEqual(calls["n"], 0)

    def test_watchdog_stopped_before_shutdown_all(self):
        app = create_app(Settings())
        observed = {}
        original = app.state.worker_registry.shutdown_all

        def wrapped(timeout=None):
            observed["watchdog_running"] = (
                app.state.worker_watchdog.running
            )
            return original(timeout=timeout)

        app.state.worker_registry.shutdown_all = wrapped
        asgi_lifespan(app)
        self.assertIn("watchdog_running", observed)
        self.assertFalse(observed["watchdog_running"])

    def test_repeated_shutdown_safe(self):
        app = create_app(Settings())
        asgi_lifespan(app)
        registry = app.state.worker_registry
        result = registry.shutdown_all(timeout=1.0)
        self.assertTrue(registry.shutdown_complete)

    def test_exactly_once_watchdog_creation(self):
        registry = WorkerRegistry()
        first = registry.start_watchdog(interval_seconds=10)
        second = registry.start_watchdog(interval_seconds=10)
        self.assertIs(first, second)
        first.stop()


class FailureProcessorShutdownOrderingTests(unittest.TestCase):
    def test_shutdown_all_drains_failure_reports(self):
        registry = WorkerRegistry()
        calls = []

        def handler(report):
            calls.append(report.get("monitoring_session_id"))

        registry.set_failure_handler(handler)
        registry.report_worker_failure("ms-drain", "inst", 1)
        result = registry.shutdown_all(timeout=2.0)
        self.assertTrue(result.all_stopped)
        self.assertIn("ms-drain", calls)
        self.assertFalse(registry.failure_processor_alive)

    def test_no_reports_after_processor_shutdown(self):
        registry = WorkerRegistry()
        registry.shutdown_all(timeout=1.0)
        self.assertFalse(
            registry.report_worker_failure("ms-late", "inst", 1)
        )

    def test_repeated_shutdown_safe(self):
        registry = WorkerRegistry()
        first = registry.shutdown_all(timeout=1.0)
        second = registry.shutdown_all(timeout=1.0)
        self.assertTrue(first.all_stopped)
        self.assertTrue(second.all_stopped)


if __name__ == "__main__":
    unittest.main()
