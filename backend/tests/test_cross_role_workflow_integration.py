"""Cross-role workflow integration tests."""

import unittest

from tests.api_integration_support import (
    ApiIntegrationTestBase,
    seed_supervisor_assignment,
    seed_user,
)


class CrossRoleWorkflowIntegrationTests(ApiIntegrationTestBase, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.session = self.session_factory()
        self.admin = seed_user(
            self.session, email="admin@example.com", password="password123",
            role="administrator",
        )
        self.supervisor = seed_user(
            self.session, email="supervisor@example.com",
            password="password123", role="supervisor",
        )
        self.student = seed_user(
            self.session, email="student@example.com", password="password123",
            role="student",
        )
        self.other_student = seed_user(
            self.session, email="other@example.com", password="password123",
            role="student",
        )
        self.session.close()

        # Admin creates and publishes an exam.
        self.login("admin@example.com", "password123")
        response = self.client.post(
            "/api/v1/exams",
            json={
                "title": "Cross Role Exam",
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

        # Admin schedules a session.
        response = self.client.post(
            "/api/v1/exam-sessions",
            json={
                "exam_id": self.exam_id,
                "scheduled_start": "2025-01-01T00:00:00Z",
                "scheduled_end": "2027-12-31T23:59:59Z",
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.exam_session_id = response.json()["id"]

        # Admin assigns the student.
        response = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/participants",
            json={"student_id": self.student.id},
        )
        self.assertEqual(response.status_code, 201, response.text)

        # Admin assigns the supervisor.
        fixture = self.session_factory()
        seed_supervisor_assignment(
            fixture,
            exam_session_id=self.exam_session_id,
            supervisor_id=self.supervisor.id,
        )
        fixture.close()

        # Admin starts the session.
        response = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/start"
        )
        self.assertEqual(response.status_code, 200, response.text)

    def test_cross_role_workflow(self):
        # Student discovers the session.
        self.login("student@example.com", "password123")
        response = self.client.get("/api/v1/me/exam-sessions")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(response.json()), 1)

        # Student joins.
        response = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/join"
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["join_status"], "joined")

        # Student acknowledges monitoring notice.
        response = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}"
            "/monitoring-notice-acknowledgement",
            json={"notice_version": "1"},
        )
        self.assertEqual(response.status_code, 200, response.text)

        # Student starts monitoring.
        response = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}"
            "/monitoring-session"
        )
        self.assertEqual(response.status_code, 201, response.text)
        monitoring_id = response.json()["monitoring_session"]["id"]

        # Monitoring response excludes worker internals.
        self.assertNotIn("worker_available", response.json())
        self.assertNotIn("worker_state", response.json())

        # Supervisor sees the assigned session.
        self.login("supervisor@example.com", "password123")
        response = self.client.get(
            f"/api/v1/exam-sessions/{self.exam_session_id}"
        )
        self.assertEqual(response.status_code, 200, response.text)

        response = self.client.get(
            f"/api/v1/exam-sessions/{self.exam_session_id}"
            "/monitoring-sessions"
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["total"], 1)

        # Supervisor inspects monitoring session and creates a review.
        response = self.client.get(
            f"/api/v1/monitoring-sessions/{monitoring_id}"
        )
        self.assertEqual(response.status_code, 200, response.text)

        response = self.client.post(
            f"/api/v1/monitoring-sessions/{monitoring_id}/reviews",
            json={"decision": "no_issue", "notes": "ok"},
        )
        self.assertEqual(response.status_code, 201, response.text)

        # Student submits participation.
        self.login("student@example.com", "password123")
        response = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/submit"
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["join_status"], "submitted")

        # Duplicate submission is idempotent.
        response = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/submit"
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["join_status"], "submitted")

        # Admin inspects session and participation history.
        self.login("admin@example.com", "password123")
        response = self.client.get(
            f"/api/v1/exam-sessions/{self.exam_session_id}"
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"], "running")

        response = self.client.get(
            f"/api/v1/exam-sessions/{self.exam_session_id}/participants"
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(response.json()), 1)
        self.assertEqual(
            response.json()[0]["join_status"], "submitted"
        )

        # Supervisor review history reflects the review.
        self.login("supervisor@example.com", "password123")
        response = self.client.get(
            f"/api/v1/monitoring-sessions/{monitoring_id}/reviews"
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["total"], 1)

        # Student final context is submitted, not active monitoring.
        self.login("student@example.com", "password123")
        response = self.client.get(
            f"/api/v1/exam-sessions/{self.exam_session_id}"
            "/student-context"
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            response.json()["monitoring"]["readiness"], "completed"
        )
        self.assertFalse(response.json()["actions"]["can_submit"])

    def test_authorization_isolation(self):
        # Unassigned supervisor cannot access the session.
        other_supervisor = None
        self.session = self.session_factory()
        other_supervisor = seed_user(
            self.session, email="other-sup@example.com",
            password="password123", role="supervisor",
        )
        self.session.close()
        self.login("other-sup@example.com", "password123")
        response = self.client.get(
            f"/api/v1/exam-sessions/{self.exam_session_id}"
        )
        self.assertEqual(response.status_code, 403, response.text)

        # Other student cannot access the session.
        self.login("other@example.com", "password123")
        response = self.client.get(
            f"/api/v1/exam-sessions/{self.exam_session_id}"
        )
        self.assertEqual(response.status_code, 403, response.text)

        # Student cannot modify lifecycle.
        response = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/finish"
        )
        self.assertIn(response.status_code, (403, 404), response.text)

        # Student cannot assign supervisors.
        self.login("student@example.com", "password123")
        response = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/supervisors",
            json={"supervisor_id": self.supervisor.id},
        )
        self.assertEqual(response.status_code, 403, response.text)

        # Supervisor cannot perform admin lifecycle operations.
        self.login("supervisor@example.com", "password123")
        response = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/finish"
        )
        self.assertEqual(response.status_code, 403, response.text)

    def test_draft_exam_hidden_from_student(self):
        self.login("admin@example.com", "password123")
        response = self.client.post(
            "/api/v1/exams",
            json={
                "title": "Draft Exam",
                "description": None,
                "scheduled_start": None,
                "scheduled_end": None,
                "duration_minutes": 30,
                "status": "draft",
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        draft_exam_id = response.json()["id"]

        self.login("student@example.com", "password123")
        response = self.client.get(f"/api/v1/exams/{draft_exam_id}")
        self.assertIn(response.status_code, (403, 404, 409), response.text)
