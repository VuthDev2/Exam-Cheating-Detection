"""API integration tests for authentication and session revocation."""

import unittest

from tests.api_integration_support import ApiIntegrationTestBase, seed_user


class AuthIntegrationTests(ApiIntegrationTestBase, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.session = self.session_factory()
        self.admin = seed_user(
            self.session, email="admin@example.com", password="password123",
            role="administrator",
        )
        self.student = seed_user(
            self.session, email="student@example.com", password="password123",
            role="student",
        )
        self.session.close()

    def test_login_success(self):
        response = self.client.post(
            "/api/v1/auth/login",
            json={"email": "admin@example.com", "password": "password123"},
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["token_type"], "bearer")
        self.assertIn("access_token", body)
        self.assertEqual(body["user"]["email"], "admin@example.com")

    def test_login_invalid_credentials(self):
        response = self.client.post(
            "/api/v1/auth/login",
            json={"email": "admin@example.com", "password": "wrong"},
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"]["code"], "unauthorized")

    def test_login_missing_credentials(self):
        response = self.client.post("/api/v1/auth/login", json={})
        self.assertEqual(response.status_code, 422)

    def test_login_malformed_body(self):
        response = self.client.post(
            "/api/v1/auth/login", content="{not json"
        )
        self.assertEqual(response.status_code, 422)

    def test_auth_me_with_token(self):
        self.login("admin@example.com", "password123")
        response = self.client.get("/api/v1/auth/me")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["email"], "admin@example.com")

    def test_auth_me_missing_token(self):
        response = self.client.get("/api/v1/auth/me")
        self.assertEqual(response.status_code, 401)

    def test_auth_me_invalid_token(self):
        self.client.headers.update({"Authorization": "Bearer not-a-token"})
        response = self.client.get("/api/v1/auth/me")
        self.assertEqual(response.status_code, 401)

    def test_logout_rejects_token(self):
        self.login("student@example.com", "password123")
        response = self.client.post("/api/v1/auth/logout")
        self.assertEqual(response.status_code, 204)
        response = self.client.get("/api/v1/auth/me")
        self.assertEqual(response.status_code, 401)

    def test_logout_all_revokes_sessions(self):
        first = self.client.post(
            "/api/v1/auth/login",
            json={"email": "student@example.com", "password": "password123"},
        ).json()["access_token"]
        second = self.client.post(
            "/api/v1/auth/login",
            json={"email": "student@example.com", "password": "password123"},
        ).json()["access_token"]

        self.client.headers.update({"Authorization": f"Bearer {first}"})
        response = self.client.post("/api/v1/auth/logout-all")
        self.assertEqual(response.status_code, 204)

        for token in (first, second):
            self.client.headers.update({"Authorization": f"Bearer {token}"})
            response = self.client.get("/api/v1/auth/me")
            self.assertEqual(response.status_code, 401)

    def test_revoke_specific_session(self):
        login_response = self.client.post(
            "/api/v1/auth/login",
            json={"email": "student@example.com", "password": "password123"},
        ).json()
        token = login_response["access_token"]

        sessions = self.client.get(
            "/api/v1/auth/sessions",
            headers={"Authorization": f"Bearer {token}"},
        ).json()
        session_id = sessions[0]["id"]

        response = self.client.delete(
            f"/api/v1/auth/sessions/{session_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(response.status_code, 204)

        self.client.headers.update({"Authorization": f"Bearer {token}"})
        response = self.client.get("/api/v1/auth/me")
        self.assertEqual(response.status_code, 401)

    def test_cannot_revoke_other_users_session(self):
        student_token = self.client.post(
            "/api/v1/auth/login",
            json={"email": "student@example.com", "password": "password123"},
        ).json()["access_token"]

        admin_token = self.client.post(
            "/api/v1/auth/login",
            json={"email": "admin@example.com", "password": "password123"},
        ).json()["access_token"]

        sessions = self.client.get(
            "/api/v1/auth/sessions",
            headers={"Authorization": f"Bearer {student_token}"},
        ).json()
        session_id = sessions[0]["id"]

        response = self.client.delete(
            f"/api/v1/auth/sessions/{session_id}",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        self.assertEqual(response.status_code, 404)

    def test_disable_user_revokes_sessions(self):
        student_token = self.client.post(
            "/api/v1/auth/login",
            json={"email": "student@example.com", "password": "password123"},
        ).json()["access_token"]

        admin_token = self.client.post(
            "/api/v1/auth/login",
            json={"email": "admin@example.com", "password": "password123"},
        ).json()["access_token"]
        self.client.headers.update({"Authorization": f"Bearer {admin_token}"})

        response = self.client.patch(
            f"/api/v1/users/{self.student.id}",
            json={"status": "disabled"},
        )
        self.assertEqual(response.status_code, 200)

        self.client.headers.update({"Authorization": f"Bearer {student_token}"})
        response = self.client.get("/api/v1/auth/me")
        self.assertEqual(response.status_code, 401)
