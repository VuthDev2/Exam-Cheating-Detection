"""Stage 8.4-I: worker registry and application shutdown tests."""

import asyncio
import threading
import time
import unittest
import uuid

import api.main as api_main
from api.main import create_app
from api.worker_registry import WorkerRegistry, WorkerShutdownError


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


class WorkerRegistryTests(unittest.TestCase):
    def setUp(self):
        self.registry = WorkerRegistry()

    def test_registry_initialization(self):
        self.assertEqual(self.registry.snapshot()["worker_count"], 0)
        self.assertEqual(
            self.registry.snapshot()["reservation_count"], 0
        )
        self.assertFalse(self.registry.shutdown_failed)

    def test_independent_registries(self):
        app1 = create_app()
        app2 = create_app()
        self.assertIsNot(
            app1.state.worker_registry, app2.state.worker_registry
        )

    def test_successful_registration(self):
        worker = FakeWorker()
        self.registry.register("session-1", worker)
        self.assertIs(self.registry.get("session-1"), worker)
        self.assertEqual(
            self.registry.snapshot()["worker_count"], 1
        )

    def test_duplicate_registration_returns_existing(self):
        first = FakeWorker()
        second = FakeWorker()
        self.registry.register("session-1", first)
        returned = self.registry.register("session-1", second)
        self.assertIs(returned, first)
        self.assertIs(self.registry.get("session-1"), first)

    def test_concurrent_reservation(self):
        results = []

        def attempt():
            results.append(self.registry.reserve("session-1"))

        threads = [
            threading.Thread(target=attempt) for _ in range(10)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(results.count(True), 1)
        self.assertEqual(results.count(False), 9)

    def test_start_worker_success(self):
        worker = FakeWorker()

        def factory():
            return worker

        returned, created = self.registry.start_worker(
            "session-1", factory
        )
        self.assertTrue(created)
        self.assertIs(returned, worker)
        self.assertTrue(worker.started)
        self.assertIs(self.registry.get("session-1"), worker)

    def test_start_worker_duplicate(self):
        first = FakeWorker()

        def factory():
            return first

        self.registry.start_worker("session-1", factory)
        second = FakeWorker()

        def factory2():
            return second

        returned, created = self.registry.start_worker(
            "session-1", factory2
        )
        self.assertFalse(created)
        self.assertIs(returned, first)
        self.assertFalse(second.started)

    def test_startup_failure_cleans_reservation(self):
        def factory():
            raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            self.registry.start_worker("session-1", factory)
        self.assertIsNone(self.registry.get("session-1"))
        snapshot = self.registry.snapshot()
        self.assertEqual(snapshot["reservation_count"], 0)
        self.assertEqual(snapshot["worker_count"], 0)

    def test_individual_shutdown(self):
        worker = FakeWorker()
        self.registry.register("session-1", worker)
        report = self.registry.stop("session-1", timeout=1.0)
        self.assertTrue(report["ok"])
        self.assertTrue(worker.stopped)
        self.assertEqual(worker.stop_calls, 1)
        self.assertIsNone(self.registry.get("session-1"))

    def test_repeated_shutdown(self):
        worker = FakeWorker()
        self.registry.register("session-1", worker)
        first = self.registry.stop("session-1", timeout=1.0)
        second = self.registry.stop("session-1", timeout=1.0)
        self.assertTrue(first["ok"])
        self.assertTrue(second["ok"])
        self.assertEqual(worker.stop_calls, 1)

    def test_shutdown_timeout_reporting(self):
        worker = FakeWorker(should_stop=False)
        self.registry.register("session-1", worker)
        with self.assertRaises(WorkerShutdownError):
            self.registry.stop("session-1", timeout=0.1)
        self.assertTrue(self.registry.shutdown_failed)
        snapshot = self.registry.snapshot()
        self.assertTrue(
            any(item["thread_alive"] for item in snapshot["workers"])
        )

    def test_status_snapshot(self):
        worker = FakeWorker()
        self.registry.register("session-1", worker)
        snapshot = self.registry.snapshot()
        self.assertEqual(snapshot["worker_count"], 1)
        self.assertEqual(len(snapshot["workers"]), 1)
        self.assertEqual(
            snapshot["workers"][0]["monitoring_session_id"],
            "session-1",
        )
        self.assertFalse(
            "worker" in snapshot["workers"][0]
        )

    def test_shutdown_all(self):
        worker1 = FakeWorker()
        worker2 = FakeWorker()
        self.registry.register("s1", worker1)
        self.registry.register("s2", worker2)
        result = self.registry.shutdown_all(timeout=1.0)
        self.assertTrue(result.all_stopped)
        self.assertEqual(sorted(result.stopped), ["s1", "s2"])
        self.assertEqual(result.failed, [])

    def test_concurrent_start_worker(self):
        started = threading.Event()
        release = threading.Event()
        workers = []

        def factory():
            started.set()
            release.wait(timeout=5)
            worker = FakeWorker()
            workers.append(worker)
            return worker

        results = []

        def attempt():
            try:
                result = self.registry.start_worker("session-1", factory)
                results.append(result)
            except Exception as error:
                results.append(error)

        threads = [
            threading.Thread(target=attempt) for _ in range(5)
        ]
        for thread in threads:
            thread.start()
        started.wait(timeout=5)
        release.set()
        for thread in threads:
            thread.join(timeout=5)
        created_count = sum(
            1 for result in results
            if isinstance(result, tuple) and result[1] is True
        )
        self.assertEqual(created_count, 1)
        self.assertEqual(len(workers), 1)


class LifespanShutdownTests(unittest.TestCase):
    def test_lifespan_shutdown_ordering_and_db_disposal(self):
        app = create_app()
        registry = app.state.worker_registry
        worker = FakeWorker()
        registry.register("session-1", worker)

        calls = []

        original_shutdown = api_main.shutdown_database

        def tracked_shutdown():
            calls.append("shutdown_database")
            return original_shutdown()

        api_main.shutdown_database = tracked_shutdown
        try:
            async def run():
                async with app.router.lifespan_context(app):
                    pass

            asyncio.run(run())
        finally:
            api_main.shutdown_database = original_shutdown

        self.assertTrue(worker.stopped)
        self.assertIn("shutdown_database", calls)

    def test_lifespan_timeout_does_not_dispose_database(self):
        app = create_app()
        registry = app.state.worker_registry
        worker = FakeWorker(should_stop=False)
        registry.register("session-1", worker)

        calls = []

        original_shutdown = api_main.shutdown_database

        def tracked_shutdown():
            calls.append("shutdown_database")
            return original_shutdown()

        api_main.shutdown_database = tracked_shutdown
        try:
            async def run():
                async with app.router.lifespan_context(app):
                    pass

            with self.assertRaises(RuntimeError):
                asyncio.run(run())
        finally:
            api_main.shutdown_database = original_shutdown

        self.assertNotIn("shutdown_database", calls)

    def test_no_worker_activity_during_import(self):
        # Importing the module creates an app and registry, but no workers.
        self.assertEqual(
            api_main.app.state.worker_registry.snapshot()["worker_count"], 0
        )


if __name__ == "__main__":
    unittest.main()
