"""Stage 8.4-L2: worker registry shutdown coordination tests."""

import threading
import time
import unittest

from api.worker_registry import (
    WorkerRegistry,
    WorkerShutdownError,
)


class FakeWorker:
    def __init__(self, *, should_stop=True, thread_alive=False):
        self.started = False
        self.stopped = False
        self.stop_calls = 0
        self.should_stop = should_stop
        self._thread_alive = thread_alive

    def start(self):
        self.started = True

    def stop(self, timeout=None):
        self.stop_calls += 1
        if not self.should_stop:
            return {
                "delivery_thread_alive": True,
                "shutdown_complete": False,
                "ok": False,
            }
        self.stopped = True
        return {
            "delivery_thread_alive": False,
            "shutdown_complete": True,
            "ok": True,
        }

    @property
    def thread(self):
        class Thread:
            def is_alive(self_inner):
                return self._thread_alive

        return Thread()


class WorkerRegistryShutdownTests(unittest.TestCase):
    def test_initial_shutdown_flags(self):
        registry = WorkerRegistry()
        self.assertFalse(registry.shutting_down)
        self.assertFalse(registry.shutdown_complete)

    def test_begin_shutdown_sets_flag(self):
        registry = WorkerRegistry()
        registry.begin_shutdown()
        self.assertTrue(registry.shutting_down)

    def test_reservation_rejected_after_shutdown_begins(self):
        registry = WorkerRegistry()
        registry.begin_shutdown()
        self.assertFalse(registry.reserve("session-1"))

    def test_shutdown_all_sets_complete(self):
        registry = WorkerRegistry()
        result = registry.shutdown_all(timeout=1.0)
        self.assertTrue(registry.shutting_down)
        self.assertTrue(registry.shutdown_complete)
        self.assertTrue(result.all_stopped)

    def test_no_registration_after_shutdown(self):
        registry = WorkerRegistry()
        registry.shutdown_all(timeout=1.0)
        worker = FakeWorker()
        with self.assertRaises(WorkerShutdownError):
            registry.register("session-1", worker)

    def test_shutdown_races_with_in_progress_reservation(self):
        registry = WorkerRegistry()
        started = threading.Event()
        release = threading.Event()
        outcome = {}

        def factory():
            started.set()
            release.wait(timeout=5)
            return FakeWorker()

        def run_start():
            try:
                result = registry.start_worker("session-1", factory)
                outcome["result"] = result
            except Exception as error:
                outcome["error"] = error

        start_thread = threading.Thread(target=run_start)
        start_thread.start()
        started.wait(timeout=5)

        shutdown_thread = threading.Thread(
            target=lambda: registry.shutdown_all(timeout=1.0)
        )
        shutdown_thread.start()
        time.sleep(0.1)
        release.set()

        start_thread.join(timeout=5)
        shutdown_thread.join(timeout=5)

        self.assertIsNone(registry.get("session-1"))
        self.assertEqual(registry.snapshot()["reservation_count"], 0)
        self.assertIn("error", outcome)

    def test_shutdown_races_with_worker_construction(self):
        registry = WorkerRegistry()
        constructed = threading.Event()
        release = threading.Event()
        worker_holder = {}

        def factory():
            worker = FakeWorker()
            worker_holder["worker"] = worker
            constructed.set()
            release.wait(timeout=5)
            return worker

        started_outcome = {}

        def run_start():
            try:
                result = registry.start_worker("session-1", factory)
                started_outcome["result"] = result
            except Exception as error:
                started_outcome["error"] = error

        start_thread = threading.Thread(target=run_start)
        start_thread.start()
        constructed.wait(timeout=5)

        # Begin shutdown while the factory has constructed but not
        # returned the worker.
        registry.begin_shutdown()
        release.set()

        start_thread.join(timeout=5)

        self.assertIsNone(registry.get("session-1"))
        stopped_worker = worker_holder.get("worker")
        if stopped_worker is not None:
            self.assertTrue(stopped_worker.stopped)


if __name__ == "__main__":
    unittest.main()