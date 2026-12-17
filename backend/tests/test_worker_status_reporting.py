"""Stage 8.5-C3: worker status reporting tests."""

import threading
import time
import unittest

from monitoring.session_event_worker import (
    SessionEventWorker,
    build_session_worker,
)
from monitoring.event_record import StructuredEventRecord


class FakeAdapter:
    def persist(self, monitoring_session_id, records):
        return [record.id for record in records]


class WorkerStatusReportingTests(unittest.TestCase):

    def test_thread_stays_alive_after_status_failure(self):
        reported = []

        def failing_reporter(expected, new_status, **kwargs):
            reported.append((expected, new_status))
            raise RuntimeError("status database unavailable")

        worker = build_session_worker(
            "session-1",
            FakeAdapter(),
            status_reporter=failing_reporter,
        )
        worker.start()
        time.sleep(0.1)
        self.assertTrue(worker._delivery_thread.is_alive())
        worker.stop()
        self.assertTrue(reported)

    def test_report_status_returns_none_on_failure(self):
        def failing_reporter(expected, new_status, **kwargs):
            raise RuntimeError("boom")

        worker = SessionEventWorker(
            "session-2",
            FakeAdapter(),
            lambda sink: None,
            status_reporter=failing_reporter,
        )
        # engine_factory returns None, so avoid start; call reporter directly.
        result = worker._report_status(("connecting",), "calibrating")
        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
