"""API integration test for append-only duplicate reviews."""

import unittest
import uuid

from tests.api_integration_support import (
    ApiIntegrationTestBase,
    seed_supervisor_assignment,
    seed_user,
)


class MonitoringDuplicateReviewApiTests(ApiIntegrationTestBase, unittest.TestCase):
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
        fixture = self.session_factory()
        seed_supervisor_assignment(
            fixture,
            exam_session_id=self.exam_session_id,
            supervisor_id=self.supervisor.id,
        )
        fixture.close()

        self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/participants",
            json={"student_id": self.student.id},
        )

        self.login("admin@example.com", "password123")
        start = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/start"
        )
        self.assertEqual(start.status_code, 200, start.text)

        self.login("student@example.com", "password123")
        self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/join"
        )
        self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/monitoring-notice-acknowledgement",
            json={"notice_version": "1"},
        )

        response = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/monitoring-session"
        )
        self.assertEqual(response.status_code, 201)
        self.monitoring_id = response.json()["monitoring_session"]["id"]

        self.login("supervisor@example.com", "password123")

    def test_duplicate_review_creates_new_row(self):
        first = self.client.post(
            f"/api/v1/monitoring-sessions/{self.monitoring_id}/reviews",
            json={"decision": "no_issue", "notes": "first"},
        )
        self.assertEqual(first.status_code, 201)
        first_id = first.json()["id"]

        second = self.client.post(
            f"/api/v1/monitoring-sessions/{self.monitoring_id}/reviews",
            json={"decision": "no_issue", "notes": "second"},
        )
        self.assertEqual(second.status_code, 201)
        second_id = second.json()["id"]

        self.assertNotEqual(first_id, second_id)

        listing = self.client.get(
            f"/api/v1/monitoring-sessions/{self.monitoring_id}/reviews"
        )
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.json()["total"], 2)

        ids = [item["id"] for item in listing.json()["items"]]
        self.assertIn(first_id, ids)
        self.assertIn(second_id, ids)

        first_item = next(
            item for item in listing.json()["items"] if item["id"] == first_id
        )
        self.assertEqual(first_item["notes"], "first")


if __name__ == "__main__":
    unittest.main()
