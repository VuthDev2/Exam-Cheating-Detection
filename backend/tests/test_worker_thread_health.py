"""Phase 8.3-C1: worker registry thread health tests."""

import threading
import time
import unittest

from api.worker_registry import WorkerRegistry


class _LiveThread:
    def is_alive(self):
        return True


class _DeadThread:
    def is_alive(self):
        return False


class FakeWorker:
    def __init__(self, thread=None, should_stop=True):
        self._delivery_thread = thread
        self.started = False
        self.stopped = False
        self._should_stop = should_stop

    def start(self):
        self.started = True

    def stop(self, timeout=None):
        self.stopped = True
        if not self._should_stop:
            return {
                "delivery_thread_alive": True,
                "shutdown_complete": False,
                "ok": False,
            }
        return {
            "delivery_thread_alive": False,
            "shutdown_complete": True,
            "ok": True,
        }


class WorkerThreadHealthTests(unittest.TestCase):

    def test_registered_live_worker_is_available(self):
        registry = WorkerRegistry()
        worker = FakeWorker(thread=_LiveThread())
        registry.register("ms-live", worker)
        self.assertTrue(registry.worker_thread_alive("ms-live"))
        from api.routers.monitoring_sessions import _worker_availability
        available, state = _worker_availability(registry, "ms-live")
        self.assertTrue(available)
        self.assertEqual(state, "running")

    def test_registered_dead_worker_is_unavailable(self):
        registry = WorkerRegistry()
        worker = FakeWorker(thread=_DeadThread())
        registry.register("ms-dead", worker)
        self.assertFalse(registry.worker_thread_alive("ms-dead"))
        from api.routers.monitoring_sessions import _worker_availability
        available, state = _worker_availability(registry, "ms-dead")
        self.assertFalse(available)
        self.assertEqual(state, "unavailable")

    def test_dead_worker_distinguishable_from_missing_entry(self):
        registry = WorkerRegistry()
        worker = FakeWorker(thread=_DeadThread())
        registry.register("ms-dead", worker)
        self.assertIsNotNone(registry.get_entry("ms-dead"))
        self.assertIsNone(registry.get_entry("ms-missing"))
        self.assertFalse(registry.worker_thread_alive("ms-missing"))

    def test_worker_startup_race(self):
        registry = WorkerRegistry()
        self.assertTrue(registry.reserve("ms-starting"))
        entry = registry.get_entry("ms-starting")
        self.assertEqual(entry.state, "starting")
        self.assertIsNone(entry.worker)
        self.assertFalse(registry.worker_thread_alive("ms-starting"))
        from api.routers.monitoring_sessions import _worker_availability
        available, state = _worker_availability(registry, "ms-starting")
        self.assertFalse(available)
        self.assertEqual(state, "unavailable")

    def test_worker_shutdown_race(self):
        registry = WorkerRegistry()
        worker = FakeWorker(thread=_LiveThread())
        registry.register("ms-stopping", worker)
        entry = registry.get_entry("ms-stopping")
        entry.state = "stopping"
        self.assertEqual(registry.get_worker_state("ms-stopping"), "stopping")
        from api.routers.monitoring_sessions import _worker_availability
        available, state = _worker_availability(registry, "ms-stopping")
        self.assertFalse(available)
        self.assertEqual(state, "unavailable")

    def test_explicitly_stopped_worker(self):
        registry = WorkerRegistry()
        worker = FakeWorker(thread=_LiveThread())
        registry.register("ms-stopped", worker)
        report = registry.stop("ms-stopped", timeout=1.0)
        self.assertTrue(report["ok"])
        self.assertIsNone(registry.get("ms-stopped"))
        self.assertEqual(registry.get_worker_state("ms-stopped"), "stopped")
        self.assertFalse(registry.worker_thread_alive("ms-stopped"))
        from api.routers.monitoring_sessions import _worker_availability
        available, state = _worker_availability(registry, "ms-stopped")
        self.assertFalse(available)
        self.assertEqual(state, "unavailable")

    def test_registry_snapshot_consistency(self):
        registry = WorkerRegistry()
        worker = FakeWorker(thread=_LiveThread())
        registry.register("ms-snapshot", worker)
        snapshot = registry.snapshot()
        entry_snapshot = next(
            item for item in snapshot["workers"]
            if item["monitoring_session_id"] == "ms-snapshot"
        )
        self.assertTrue(entry_snapshot["thread_alive"])
        self.assertEqual(entry_snapshot["state"], "running")

        dead_worker = FakeWorker(thread=_DeadThread())
        registry2 = WorkerRegistry()
        registry2.register("ms-dead-snapshot", dead_worker)
        snapshot2 = registry2.snapshot()
        entry_snapshot2 = next(
            item for item in snapshot2["workers"]
            if item["monitoring_session_id"] == "ms-dead-snapshot"
        )
        self.assertFalse(entry_snapshot2["thread_alive"])

    def test_existing_start_stop_behavior(self):
        registry = WorkerRegistry()
        worker = FakeWorker(thread=_LiveThread())
        returned, created = registry.start_worker(
            "ms-start-stop", lambda: worker
        )
        self.assertIs(returned, worker)
        self.assertTrue(created)
        self.assertTrue(worker.started)
        report = registry.stop("ms-start-stop", timeout=1.0)
        self.assertTrue(report["ok"])
        self.assertTrue(worker.stopped)


if __name__ == "__main__":
    unittest.main()
