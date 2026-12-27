"""API integration tests for monitoring sessions."""

import unittest
import uuid

from tests.api_integration_support import (
    ApiIntegrationTestBase,
    FakeWorker,
    seed_supervisor_assignment,
    seed_user,
)


class BrokenWorker(FakeWorker):
    def start(self):
        raise RuntimeError("worker unavailable")


class MonitoringIntegrationTests(ApiIntegrationTestBase, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.session = self.session_factory()
        self.admin = seed_user(
            self.session, email="admin@example.com", password="password123",
            role="administrator",
        )
        self.supervisor = seed_user(
            self.session, email="supervisor@example.com", password="password123",
            role="supervisor",
        )
        self.student = seed_user(
            self.session, email="student@example.com", password="password123",
            role="student",
        )
        self.session.close()

        self.login("admin@example.com", "password123")
        response = self.client.post(
            "/api/v1/exams",
            json={
                "title": "Exam One",
                "description": None,
                "scheduled_start": None,
                "scheduled_end": None,
                "duration_minutes": 30,
                "status": "draft",
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.exam_id = response.json()["id"]
        publish = self.client.patch(
            f"/api/v1/exams/{self.exam_id}",
            json={"status": "published"},
        )
        self.assertEqual(publish.status_code, 200, publish.text)

        response = self.client.post(
            "/api/v1/exam-sessions",
            json={
                "exam_id": self.exam_id,
                "scheduled_start": "2025-01-01T00:00:00Z",
                "scheduled_end": "2027-12-31T23:59:59Z",
            },
        )
        self.exam_session_id = response.json()["id"]

        self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/participants",
            json={"student_id": self.student.id},
        )
        fixture = self.session_factory()
        seed_supervisor_assignment(
            fixture,
            exam_session_id=self.exam_session_id,
            supervisor_id=self.supervisor.id,
        )
        fixture.close()

        self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/start"
        )

        self.login("student@example.com", "password123")
        self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/join"
        )
        self.login("supervisor@example.com", "password123")

    def test_monitoring_start_list_detail(self):
        self.login("student@example.com", "password123")
        self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/monitoring-notice-acknowledgement",
            json={"notice_version": "1"},
        )
        response = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/monitoring-session"
        )
        self.assertEqual(response.status_code, 201)
        monitoring_id = response.json()["monitoring_session"]["id"]

        response = self.client.get(
            f"/api/v1/monitoring-sessions/{monitoring_id}"
        )
        self.assertEqual(response.status_code, 200)

        self.login("supervisor@example.com", "password123")
        response = self.client.get(
            f"/api/v1/exam-sessions/{self.exam_session_id}/monitoring-sessions"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)

    def test_monitoring_events_and_reviews(self):
        self.login("student@example.com", "password123")
        self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/monitoring-notice-acknowledgement",
            json={"notice_version": "1"},
        )
        response = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/monitoring-session"
        )
        monitoring_id = response.json()["monitoring_session"]["id"]

        self.login("supervisor@example.com", "password123")
        response = self.client.get(
            f"/api/v1/monitoring-sessions/{monitoring_id}/events"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 0)

        response = self.client.post(
            f"/api/v1/monitoring-sessions/{monitoring_id}/reviews",
            json={"decision": "no_issue", "notes": "ok"},
        )
        self.assertEqual(response.status_code, 201)

        response = self.client.get(
            f"/api/v1/monitoring-sessions/{monitoring_id}/reviews"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)

    def test_monitoring_stop(self):
        self.login("student@example.com", "password123")
        self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/monitoring-notice-acknowledgement",
            json={"notice_version": "1"},
        )
        response = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/monitoring-session"
        )
        monitoring_id = response.json()["monitoring_session"]["id"]

        response = self.client.post(
            f"/api/v1/monitoring-sessions/{monitoring_id}/stop"
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            response.json()["result"],
            ("stopped", "already_stopped", "worker_not_found"),
        )

    def test_monitoring_student_cannot_access_others(self):
        self.login("student@example.com", "password123")
        self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/monitoring-notice-acknowledgement",
            json={"notice_version": "1"},
        )
        response = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/monitoring-session"
        )
        monitoring_id = response.json()["monitoring_session"]["id"]

        self.session = self.session_factory()
        other = seed_user(
            self.session, email="other@example.com", password="password123",
            role="student",
        )
        self.session.close()
        self.login("other@example.com", "password123")
        response = self.client.get(
            f"/api/v1/monitoring-sessions/{monitoring_id}"
        )
        self.assertEqual(response.status_code, 403)

    def test_worker_unavailable_returns_503(self):
        self.app.state.worker_factory = (
            lambda monitoring_session_id, **kwargs: BrokenWorker()
        )
        self.login("student@example.com", "password123")
        self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/monitoring-notice-acknowledgement",
            json={"notice_version": "1"},
        )
        response = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/monitoring-session"
        )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json()["error"]["code"], "monitoring_worker_unavailable"
        )
