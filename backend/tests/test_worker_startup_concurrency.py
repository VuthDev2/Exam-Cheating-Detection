"""Stage 8.4-L3-B: startup concurrency and availability regression tests."""

import threading
import time
import unittest

from api.worker_registry import WorkerRegistry, WorkerShutdownError


class FakeWorker:
    def __init__(self, *, should_stop=True):
        self.started = False
        self.stopped = False
        self.stop_calls = 0
        self.should_stop = should_stop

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
                return False

        return Thread()

    @property
    def state(self):
        return "running"


class WorkerStartupConcurrencyTests(unittest.TestCase):
    def setUp(self):
        self.registry = WorkerRegistry()

    def test_retry_after_factory_failure(self):
        calls = {"n": 0}

        def factory():
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("factory boom")
            return FakeWorker()

        with self.assertRaises(RuntimeError):
            self.registry.start_worker("s", factory)
        worker, created = self.registry.start_worker("s", factory)
        self.assertTrue(created)
        self.assertTrue(worker.started)
        self.assertEqual(calls["n"], 2)

    def test_retry_after_startup_failure(self):
        class BadWorker:
            def start(self):
                raise RuntimeError("start boom")

            def stop(self, timeout=None):
                return {
                    "delivery_thread_alive": False,
                    "shutdown_complete": True,
                    "ok": True,
                }

        calls = {"n": 0}

        def factory():
            calls["n"] += 1
            if calls["n"] == 1:
                return BadWorker()
            return FakeWorker()

        with self.assertRaises(RuntimeError):
            self.registry.start_worker("s", factory)
        worker, created = self.registry.start_worker("s", factory)
        self.assertTrue(created)
        self.assertTrue(worker.started)
        self.assertEqual(calls["n"], 2)

    def test_retry_after_failed_entry(self):
        def factory():
            raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            self.registry.start_worker("s", factory)
        # Entry is failed; retry succeeds.
        worker, created = self.registry.start_worker(
            "s", lambda: FakeWorker()
        )
        self.assertTrue(created)
        self.assertTrue(worker.started)

    def test_concurrent_waiters_consistent(self):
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
                results.append(
                    self.registry.start_worker("s", factory, timeout=5)
                )
            except Exception as error:  # pragma: no cover - not expected
                results.append(error)

        threads = [threading.Thread(target=attempt) for _ in range(5)]
        for thread in threads:
            thread.start()
        started.wait(timeout=5)
        release.set()
        for thread in threads:
            thread.join(timeout=5)

        created = [
            r for r in results
            if isinstance(r, tuple) and r[1] is True
        ]
        self.assertEqual(len(created), 1)
        self.assertEqual(len(workers), 1)
        for result in results:
            if isinstance(result, tuple):
                self.assertIs(result[0], workers[0])

    def test_factory_invoked_once_during_concurrent_startup(self):
        started = threading.Event()
        release = threading.Event()
        calls = {"n": 0}

        def factory():
            calls["n"] += 1
            started.set()
            release.wait(timeout=5)
            return FakeWorker()

        results = []

        def attempt():
            results.append(
                self.registry.start_worker("s", factory, timeout=5)
            )

        threads = [threading.Thread(target=attempt) for _ in range(3)]
        for thread in threads:
            thread.start()
        started.wait(timeout=5)
        release.set()
        for thread in threads:
            thread.join(timeout=5)

        self.assertEqual(calls["n"], 1)

    def test_concurrent_failure_waiters_get_safe_result(self):
        started = threading.Event()
        release = threading.Event()

        def factory():
            started.set()
            release.wait(timeout=5)
            raise RuntimeError("boom")

        results = []

        def attempt():
            try:
                results.append(
                    self.registry.start_worker("s", factory, timeout=5)
                )
            except Exception as error:
                results.append(error)

        threads = [threading.Thread(target=attempt) for _ in range(3)]
        for thread in threads:
            thread.start()
        started.wait(timeout=5)
        release.set()
        for thread in threads:
            thread.join(timeout=5)

        # The owning caller propagates the exception; waiters get
        # a safe (None, False) result.
        exceptions = [r for r in results if isinstance(r, Exception)]
        safe = [r for r in results if r == (None, False)]
        self.assertEqual(len(exceptions), 1)
        self.assertEqual(len(safe), 2)

    def test_startup_wait_timeout_handled_safely(self):
        started = threading.Event()
        release = threading.Event()

        def factory():
            started.set()
            release.wait(timeout=5)
            return FakeWorker()

        owner_result = {}

        def owner():
            try:
                owner_result["r"] = self.registry.start_worker(
                    "s", factory, timeout=5
                )
            except Exception as error:  # pragma: no cover
                owner_result["e"] = error

        thread = threading.Thread(target=owner)
        thread.start()
        started.wait(timeout=5)

        # A concurrent waiter times out instead of hanging.
        waiter_result = self.registry.start_worker(
            "s", factory, timeout=0.1
        )
        self.assertEqual(waiter_result, (None, False))

        release.set()
        thread.join(timeout=5)
        self.assertTrue(owner_result["r"][1])

    def test_no_worker_registered_after_shutdown(self):
        self.registry.begin_shutdown()
        result_tuple = self.registry.start_worker(
            "s", lambda: FakeWorker()
        )
        self.assertEqual(result_tuple, (None, False))
        self.assertIsNone(self.registry.get("s"))
        result = self.registry.shutdown_all(timeout=1.0)
        self.assertTrue(result.all_stopped)
        self.assertEqual(self.registry.snapshot()["worker_count"], 0)


class FailedWorkerAvailabilityTests(unittest.TestCase):
    def setUp(self):
        self.registry = WorkerRegistry()

    def test_failed_stop_worker_remains_unavailable_state(self):
        worker = FakeWorker(should_stop=False)
        self.registry.register("s", worker)
        with self.assertRaises(WorkerShutdownError):
            self.registry.stop("s", timeout=0.1)
        entry = self.registry.get_entry("s")
        self.assertEqual(entry.state, "failed")
        # Worker object still reports running, but registry does not.
        self.assertEqual(worker.state, "running")
        self.assertIsNotNone(self.registry.get("s"))


if __name__ == "__main__":
    unittest.main()
