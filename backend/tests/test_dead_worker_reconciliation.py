"""Phase 8.3-E1: process-local dead worker reconciliation tests."""

import threading
import time
import unittest
import uuid

from api.worker_registry import WorkerRegistry


class _DeadThread:
    def is_alive(self):
        return False


class _LiveThread:
    def is_alive(self):
        return True


class FakeWorker:
    def __init__(self, thread, instance_id=None, generation=1, alive=True):
        self._delivery_thread = thread
        self.worker_instance_id = (
            instance_id if instance_id is not None else str(uuid.uuid4())
        )
        self.worker_generation = generation


class DeadWorkerReconciliationTests(unittest.TestCase):
    def test_dead_running_worker_triggers_report(self):
        calls = []

        def handler(report):
            calls.append(report)

        registry = WorkerRegistry()
        registry.set_failure_handler(handler)
        worker = FakeWorker(_DeadThread())
        registry.register("ms-dead", worker)
        queued = registry.reconcile_dead_workers()
        self.assertEqual(queued, 1)
        registry.wait_for_failure_processing(timeout=2.0)
        self.assertEqual(len(calls), 1)
        self.assertEqual(
            calls[0]["monitoring_session_id"], "ms-dead"
        )
        self.assertEqual(
            calls[0]["worker_instance_id"],
            worker.worker_instance_id,
        )
        self.assertEqual(
            calls[0]["worker_generation"],
            worker.worker_generation,
        )

    def test_healthy_worker_unchanged(self):
        calls = []

        def handler(report):
            calls.append(report)

        registry = WorkerRegistry()
        registry.set_failure_handler(handler)
        worker = FakeWorker(_LiveThread())
        registry.register("ms-live", worker)
        queued = registry.reconcile_dead_workers()
        self.assertEqual(queued, 0)
        registry.wait_for_failure_processing(timeout=1.0)
        self.assertEqual(calls, [])

    def test_starting_worker_ignored(self):
        calls = []

        def handler(report):
            calls.append(report)

        registry = WorkerRegistry()
        registry.set_failure_handler(handler)
        registry.reserve("ms-starting")
        entry = registry.get_entry("ms-starting")
        self.assertEqual(entry.state, "starting")
        queued = registry.reconcile_dead_workers()
        self.assertEqual(queued, 0)
        self.assertEqual(calls, [])

    def test_stopping_worker_ignored(self):
        calls = []

        def handler(report):
            calls.append(report)

        registry = WorkerRegistry()
        registry.set_failure_handler(handler)
        worker = FakeWorker(_DeadThread())
        registry.register("ms-stopping", worker)
        entry = registry.get_entry("ms-stopping")
        entry.state = "stopping"
        queued = registry.reconcile_dead_workers()
        self.assertEqual(queued, 0)
        self.assertEqual(calls, [])

    def test_failed_worker_ignored(self):
        calls = []

        def handler(report):
            calls.append(report)

        registry = WorkerRegistry()
        registry.set_failure_handler(handler)
        worker = FakeWorker(_DeadThread())
        registry.register("ms-failed", worker)
        entry = registry.get_entry("ms-failed")
        entry.state = "failed"
        queued = registry.reconcile_dead_workers()
        self.assertEqual(queued, 0)
        self.assertEqual(calls, [])

    def test_event_delivery_failure_alone_not_triggered(self):
        calls = []

        def handler(report):
            calls.append(report)

        registry = WorkerRegistry()
        registry.set_failure_handler(handler)
        # Thread remains alive; delivery failure does not kill it.
        worker = FakeWorker(_LiveThread())
        registry.register("ms-delivery", worker)
        queued = registry.reconcile_dead_workers()
        self.assertEqual(queued, 0)
        self.assertEqual(calls, [])

    def test_reconciliation_idempotent(self):
        calls = []

        def handler(report):
            calls.append(report)

        registry = WorkerRegistry()
        registry.set_failure_handler(handler)
        worker = FakeWorker(_DeadThread())
        registry.register("ms-idem", worker)
        first = registry.reconcile_dead_workers()
        second = registry.reconcile_dead_workers()
        self.assertEqual(first, 1)
        self.assertEqual(second, 0)
        registry.wait_for_failure_processing(timeout=2.0)
        self.assertEqual(len(calls), 1)

    def test_callback_and_watchdog_dedup(self):
        calls = []

        def handler(report):
            calls.append(report)

        registry = WorkerRegistry()
        registry.set_failure_handler(handler)
        worker = FakeWorker(_DeadThread())
        registry.register("ms-dedup", worker)
        # Manual callback first.
        manual = registry.report_worker_failure(
            "ms-dedup",
            worker.worker_instance_id,
            worker.worker_generation,
        )
        self.assertTrue(manual)
        # Watchdog should not queue a duplicate.
        queued = registry.reconcile_dead_workers()
        self.assertEqual(queued, 0)
        registry.wait_for_failure_processing(timeout=2.0)
        self.assertEqual(len(calls), 1)

    def test_failed_report_can_be_retried(self):
        attempts = {"n": 0}

        def handler(report):
            attempts["n"] += 1
            if attempts["n"] <= 3:
                raise RuntimeError("permanent")

        registry = WorkerRegistry()
        registry.set_failure_handler(handler)
        worker = FakeWorker(_DeadThread())
        registry.register("ms-retry", worker)
        registry.reconcile_dead_workers()
        registry.wait_for_failure_processing(timeout=2.0)
        self.assertEqual(attempts["n"], 3)
        self.assertGreaterEqual(
            registry.failed_failure_report_count, 1
        )

        # Now make handler succeed and retry.
        def succeeding_handler(report):
            attempts["n"] += 1

        registry.set_failure_handler(succeeding_handler)
        retried = registry.retry_failed_reports()
        self.assertGreaterEqual(retried, 1)
        registry.wait_for_failure_processing(timeout=2.0)
        self.assertEqual(
            registry.failed_failure_report_count, 0
        )

    def test_successful_report_not_retried(self):
        calls = []

        def handler(report):
            calls.append(report)

        registry = WorkerRegistry()
        registry.set_failure_handler(handler)
        worker = FakeWorker(_DeadThread())
        registry.register("ms-success", worker)
        registry.reconcile_dead_workers()
        registry.wait_for_failure_processing(timeout=2.0)
        self.assertEqual(len(calls), 1)
        retried = registry.retry_failed_reports()
        self.assertEqual(retried, 0)
        self.assertEqual(len(calls), 1)

    def test_concurrent_retry_no_duplicate(self):
        attempts = {"n": 0}

        def handler(report):
            attempts["n"] += 1
            raise RuntimeError("permanent")

        registry = WorkerRegistry()
        registry.set_failure_handler(handler)
        worker = FakeWorker(_DeadThread())
        registry.register("ms-concurrent", worker)
        registry.reconcile_dead_workers()
        registry.wait_for_failure_processing(timeout=2.0)

        results = []

        def retry():
            results.append(registry.retry_failed_reports())

        threads = [
            threading.Thread(target=retry) for _ in range(5)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        # At most one retry should queue the report; inflight guards
        # the rest.
        self.assertLessEqual(sum(results), 1)

    def test_identity_and_generation_intact(self):
        seen = []

        def handler(report):
            seen.append(report)

        registry = WorkerRegistry()
        registry.set_failure_handler(handler)
        worker = FakeWorker(
            _DeadThread(), instance_id="inst-123", generation=7
        )
        registry.register("ms-ident", worker)
        registry.reconcile_dead_workers()
        registry.wait_for_failure_processing(timeout=2.0)
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0]["worker_instance_id"], "inst-123")
        self.assertEqual(seen[0]["worker_generation"], 7)

    def test_no_database_access(self):
        # reconcile_dead_workers must not require or touch a database.
        registry = WorkerRegistry()
        worker = FakeWorker(_DeadThread())
        registry.register("ms-nodb", worker)
        # Should not raise even with no session factory configured.
        queued = registry.reconcile_dead_workers()
        self.assertEqual(queued, 1)


if __name__ == "__main__":
    unittest.main()
