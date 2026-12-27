"""HTTP/API coverage for unexpected worker failure persistence.

Proves that a dead worker is persisted as ``failed`` through the existing
status contract, that the session is still readable afterwards, and that
the API does not report the worker as active. Does not duplicate the
lower-level WorkerWatchdog or status-service tests.
"""

import unittest

from tests.api_integration_support import (
    ApiIntegrationTestBase,
    FakeWorker,
    seed_supervisor_assignment,
    seed_user,
)


class _IdentifiedFakeWorker(FakeWorker):
    def __init__(self, worker_instance_id=None, worker_generation=None):
        super().__init__()
        self.worker_instance_id = worker_instance_id
        self.worker_generation = worker_generation


class MonitoringWorkerFailureApiTests(ApiIntegrationTestBase, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.session = self.session_factory()
        self.admin = seed_user(
            self.session, email="admin@example.com", password="password123",
            role="administrator",
        )
        self.supervisor = seed_user(
            self.session,
            email="supervisor@example.com",
            password="password123",
            role="supervisor",
        )
        self.student = seed_user(
            self.session,
            email="student@example.com",
            password="password123",
            role="student",
        )
        self.session.close()

        self.login("admin@example.com", "password123")
        exam = self.client.post(
            "/api/v1/exams",
            json={
                "title": "Worker Failure Exam",
                "description": None,
                "scheduled_start": None,
                "scheduled_end": None,
                "duration_minutes": 30,
                "status": "draft",
            },
        )
        self.assertEqual(exam.status_code, 201, exam.text)
        self.exam_id = exam.json()["id"]
        publish = self.client.patch(
            f"/api/v1/exams/{self.exam_id}",
            json={"status": "published"},
        )
        self.assertEqual(publish.status_code, 200, publish.text)

        exam_session = self.client.post(
            "/api/v1/exam-sessions",
            json={
                "exam_id": self.exam_id,
                "scheduled_start": "2025-01-01T00:00:00Z",
                "scheduled_end": "2027-12-31T23:59:59Z",
            },
        )
        self.assertEqual(exam_session.status_code, 201, exam_session.text)
        self.exam_session_id = exam_session.json()["id"]
        run_session = self.client.patch(
            f"/api/v1/exam-sessions/{self.exam_session_id}",
            json={"status": "running"},
        )
        self.assertEqual(run_session.status_code, 200, run_session.text)
        fixture = self.session_factory()
        seed_supervisor_assignment(
            fixture,
            exam_session_id=self.exam_session_id,
            supervisor_id=self.supervisor.id,
        )
        fixture.close()

        assign = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/participants",
            json={"student_id": self.student.id},
        )
        self.assertEqual(assign.status_code, 201, assign.text)

        self.login("student@example.com", "password123")
        join = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/join"
        )
        self.assertEqual(join.status_code, 200, join.text)
        ack = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/monitoring-notice-acknowledgement",
            json={"notice_version": "1"},
        )
        self.assertEqual(ack.status_code, 200, ack.text)

    def test_unexpected_worker_failure_persisted_and_not_reported_active(self):
        workers = {}

        def factory(monitoring_session_id, **kwargs):
            worker = _IdentifiedFakeWorker(
                worker_instance_id=kwargs.get("worker_instance_id"),
                worker_generation=kwargs.get("worker_generation"),
            )
            workers[monitoring_session_id] = worker
            return worker

        self.app.state.worker_factory = factory

        started = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/monitoring-session"
        )
        self.assertEqual(started.status_code, 201, started.text)
        monitoring_id = started.json()["monitoring_session"]["id"]
        self.assertEqual(started.status_code, 201)

        worker = workers[monitoring_id]
        # Simulate an unexpected worker thread exit, as the watchdog sees it.
        worker._alive = False
        import api.main as main_module

        original_get_session_factory = main_module.get_session_factory
        main_module.get_session_factory = lambda: self.session_factory
        try:
            queued = self.app.state.worker_registry.reconcile_dead_workers()
            self.assertEqual(queued, 1)
            self.assertTrue(
                self.app.state.worker_registry.wait_for_failure_processing(
                    timeout=3.0
                )
            )
        finally:
            main_module.get_session_factory = original_get_session_factory

        # Persisted status uses the existing failure contract.
        session = self.session_factory()
        try:
            from api.models.monitoring_session import MonitoringSession

            row = session.get(MonitoringSession, monitoring_id)
            self.assertIsNotNone(row)
            self.assertEqual(row.status, "failed")
            self.assertEqual(
                row.worker_instance_id, worker.worker_instance_id
            )
            self.assertEqual(
                int(row.worker_generation),
                int(worker.worker_generation),
            )
        finally:
            session.close()

        # Session is still retrievable and the API does not claim an
        # active worker.
        self.login("supervisor@example.com", "password123")
        detail = self.client.get(
            f"/api/v1/monitoring-sessions/{monitoring_id}"
        )
        self.assertEqual(detail.status_code, 200, detail.text)
        body = detail.json()
        self.assertEqual(body["status"], "failed")
        self.assertFalse(body["worker_available"])
        self.assertEqual(body["worker_state"], "unavailable")

        events = self.client.get(
            f"/api/v1/monitoring-sessions/{monitoring_id}/events"
        )
        self.assertEqual(events.status_code, 200)
        reviews = self.client.get(
            f"/api/v1/monitoring-sessions/{monitoring_id}/reviews"
        )
        self.assertEqual(reviews.status_code, 200)

        self.login("student@example.com", "password123")
        mine = self.client.get("/api/v1/me/monitoring-sessions")
        self.assertEqual(mine.status_code, 200)
        ids = [item["id"] for item in mine.json()["items"]]
        self.assertIn(monitoring_id, ids)


if __name__ == "__main__":
    unittest.main()
