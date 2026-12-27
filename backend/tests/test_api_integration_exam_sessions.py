"""API integration tests for exam sessions and participants."""

import unittest

from tests.api_integration_support import ApiIntegrationTestBase, seed_user


class ExamSessionsIntegrationTests(ApiIntegrationTestBase, unittest.TestCase):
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

    def _create_session(self):
        response = self.client.post(
            "/api/v1/exam-sessions",
            json={
                "exam_id": self.exam_id,
                "scheduled_start": "2025-01-01T00:00:00Z",
                "scheduled_end": "2027-12-31T23:59:59Z",
            },
        )
        self.assertEqual(response.status_code, 201)
        return response.json()["id"]

    def test_create_and_get_exam_session(self):
        session_id = self._create_session()
        response = self.client.get(f"/api/v1/exam-sessions/{session_id}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "scheduled")

    def test_session_lifecycle_transition(self):
        session_id = self._create_session()
        response = self.client.post(
            f"/api/v1/exam-sessions/{session_id}/start"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "running")

        self.client.post(f"/api/v1/exam-sessions/{session_id}/finish")
        response = self.client.post(
            f"/api/v1/exam-sessions/{session_id}/start"
        )
        self.assertEqual(response.status_code, 409)

    def test_assign_and_list_participants(self):
        session_id = self._create_session()
        response = self.client.post(
            f"/api/v1/exam-sessions/{session_id}/participants",
            json={"student_id": self.student.id},
        )
        self.assertEqual(response.status_code, 201)

        response = self.client.get(
            f"/api/v1/exam-sessions/{session_id}/participants"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)

    def test_duplicate_participant_assignment(self):
        session_id = self._create_session()
        self.client.post(
            f"/api/v1/exam-sessions/{session_id}/participants",
            json={"student_id": self.student.id},
        )
        response = self.client.post(
            f"/api/v1/exam-sessions/{session_id}/participants",
            json={"student_id": self.student.id},
        )
        self.assertEqual(response.status_code, 409)

    def test_invalid_student_assignment(self):
        session_id = self._create_session()
        response = self.client.post(
            f"/api/v1/exam-sessions/{session_id}/participants",
            json={"student_id": str(__import__("uuid").uuid4())},
        )
        self.assertEqual(response.status_code, 400)

    def test_student_can_join_and_submit(self):
        session_id = self._create_session()
        self.client.post(
            f"/api/v1/exam-sessions/{session_id}/participants",
            json={"student_id": self.student.id},
        )
        self.client.post(
            f"/api/v1/exam-sessions/{session_id}/start"
        )

        self.login("student@example.com", "password123")
        response = self.client.post(
            f"/api/v1/exam-sessions/{session_id}/join"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["join_status"], "joined")

        response = self.client.post(
            f"/api/v1/exam-sessions/{session_id}/submit"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["join_status"], "submitted")

    def test_student_cannot_access_unassigned_session(self):
        session_id = self._create_session()
        other_student = None
        self.session = self.session_factory()
        other_student = seed_user(
            self.session, email="other@example.com", password="password123",
            role="student",
        )
        self.session.close()

        self.login("student@example.com", "password123")
        response = self.client.get(f"/api/v1/exam-sessions/{session_id}")
        self.assertEqual(response.status_code, 403)

    def test_delete_session_conflict_with_participants(self):
        session_id = self._create_session()
        self.client.post(
            f"/api/v1/exam-sessions/{session_id}/participants",
            json={"student_id": self.student.id},
        )
        response = self.client.delete(
            f"/api/v1/exam-sessions/{session_id}"
        )
        self.assertEqual(response.status_code, 409)

    def test_student_my_sessions(self):
        session_id = self._create_session()
        self.client.post(
            f"/api/v1/exam-sessions/{session_id}/participants",
            json={"student_id": self.student.id},
        )
        self.login("student@example.com", "password123")
        response = self.client.get("/api/v1/me/exam-sessions")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)
