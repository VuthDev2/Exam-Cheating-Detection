"""API integration tests for users, exams, and role authorization."""

import uuid

import unittest

from tests.api_integration_support import ApiIntegrationTestBase, seed_user


class UsersExamsIntegrationTests(ApiIntegrationTestBase, unittest.TestCase):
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

    def _login(self, email):
        self.login(email, "password123")

    def test_student_cannot_list_users(self):
        self._login("student@example.com")
        response = self.client.get("/api/v1/users")
        self.assertEqual(response.status_code, 403)

    def test_supervisor_cannot_list_users(self):
        self._login("supervisor@example.com")
        response = self.client.get("/api/v1/users")
        self.assertEqual(response.status_code, 403)

    def test_admin_can_create_and_get_user(self):
        self._login("admin@example.com")
        response = self.client.post(
            "/api/v1/users",
            json={
                "email": "newstudent@example.com",
                "full_name": "New Student",
                "password": "password123",
                "role": "student",
            },
        )
        self.assertEqual(response.status_code, 201)
        user_id = response.json()["id"]

        response = self.client.get(f"/api/v1/users/{user_id}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["email"], "newstudent@example.com")

    def test_duplicate_email_conflict(self):
        self._login("admin@example.com")
        payload = {
            "email": "duplicate@example.com",
            "full_name": "Duplicate",
            "password": "password123",
            "role": "student",
        }
        self.client.post("/api/v1/users", json=payload)
        response = self.client.post("/api/v1/users", json=payload)
        self.assertEqual(response.status_code, 409)

    def test_missing_user_returns_404(self):
        self._login("admin@example.com")
        response = self.client.get(f"/api/v1/users/{uuid.uuid4()}")
        self.assertEqual(response.status_code, 404)

    def test_admin_can_update_and_disable_user(self):
        self._login("admin@example.com")
        response = self.client.post(
            "/api/v1/users",
            json={
                "email": "disableme@example.com",
                "full_name": "Disable Me",
                "password": "password123",
                "role": "student",
            },
        )
        user_id = response.json()["id"]

        response = self.client.patch(
            f"/api/v1/users/{user_id}",
            json={"status": "disabled"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "disabled")

    def test_supervisor_cannot_create_exam(self):
        self._login("supervisor@example.com")
        response = self.client.post(
            "/api/v1/exams",
            json={
                "title": "Exam One",
                "description": "desc",
                "scheduled_start": None,
                "scheduled_end": None,
                "duration_minutes": 30,
                "status": "draft",
            },
        )
        self.assertEqual(response.status_code, 403)

    def test_admin_can_create_exam(self):
        self._login("admin@example.com")
        response = self.client.post(
            "/api/v1/exams",
            json={
                "title": "Exam One",
                "description": "desc",
                "scheduled_start": None,
                "scheduled_end": None,
                "duration_minutes": 30,
                "status": "draft",
            },
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["title"], "Exam One")

    def test_student_cannot_create_exam(self):
        self._login("student@example.com")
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
        self.assertEqual(response.status_code, 403)

    def test_supervisor_cannot_access_other_exam(self):
        self._login("admin@example.com")
        response = self.client.post(
            "/api/v1/exams",
            json={
                "title": "Admin Exam",
                "description": None,
                "scheduled_start": None,
                "scheduled_end": None,
                "duration_minutes": 30,
                "status": "draft",
            },
        )
        exam_id = response.json()["id"]

        self._login("supervisor@example.com")
        response = self.client.get(f"/api/v1/exams/{exam_id}")
        self.assertEqual(response.status_code, 403)

    def test_exam_status_transition(self):
        self._login("admin@example.com")
        response = self.client.post(
            "/api/v1/exams",
            json={
                "title": "Transition Exam",
                "description": None,
                "scheduled_start": None,
                "scheduled_end": None,
                "duration_minutes": 30,
                "status": "draft",
            },
        )
        exam_id = response.json()["id"]

        response = self.client.patch(
            f"/api/v1/exams/{exam_id}",
            json={"status": "published"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "published")

        response = self.client.patch(
            f"/api/v1/exams/{exam_id}",
            json={"status": "draft"},
        )
        self.assertEqual(response.status_code, 409)

    def test_delete_exam_with_session_conflict(self):
        self._login("admin@example.com")
        response = self.client.post(
            "/api/v1/exams",
            json={
                "title": "Delete Exam",
                "description": None,
                "scheduled_start": None,
                "scheduled_end": None,
                "duration_minutes": 30,
                "status": "draft",
            },
        )
        exam_id = response.json()["id"]
        response = self.client.patch(
            f"/api/v1/exams/{exam_id}",
            json={"status": "published"},
        )
        self.assertEqual(response.status_code, 200)

        response = self.client.post(
            "/api/v1/exam-sessions",
            json={
                "exam_id": exam_id,
                "scheduled_start": "2026-01-01T10:00:00Z",
                "scheduled_end": "2026-01-01T11:00:00Z",
            },
        )
        self.assertEqual(response.status_code, 201)

        response = self.client.delete(f"/api/v1/exams/{exam_id}")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"]["code"], "exam_not_deletable")
