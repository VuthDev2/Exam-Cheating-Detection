"""Integration tests for shareable exam-link join and join codes."""

import unittest

from tests.api_integration_support import ApiIntegrationTestBase, seed_user


class ExamSessionLinkJoinTests(ApiIntegrationTestBase, unittest.TestCase):
    def setUp(self):
        super().setUp()
        session = self.session_factory()
        seed_user(
            session,
            email="admin@college.edu",
            password="password123",
            role="administrator",
        )
        seed_user(
            session,
            email="student@college.edu",
            password="password123",
            role="student",
        )
        session.close()

        self.login("admin@college.edu", "password123")
        exam_res = self.client.post(
            "/api/v1/exams",
            json={
                "title": "Midterm CS101",
                "description": "Closed book",
                "scheduled_start": None,
                "scheduled_end": None,
                "duration_minutes": 60,
                "status": "draft",
            },
        )
        self.assertEqual(exam_res.status_code, 201, exam_res.text)
        self.exam_id = exam_res.json()["id"]
        pub_res = self.client.patch(
            f"/api/v1/exams/{self.exam_id}",
            json={"status": "published"},
        )
        self.assertEqual(pub_res.status_code, 200, pub_res.text)

    def _create_and_start_session(self, *, allow_link_join: bool, join_code=None):
        self.login("admin@college.edu", "password123")
        res = self.client.post(
            "/api/v1/exam-sessions",
            json={
                "exam_id": self.exam_id,
                "scheduled_start": "2025-01-01T00:00:00Z",
                "scheduled_end": "2027-12-31T23:59:59Z",
                "allow_link_join": allow_link_join,
                "join_code": join_code,
            },
        )
        self.assertEqual(res.status_code, 201, res.text)
        sid = res.json()["id"]
        start = self.client.post(f"/api/v1/exam-sessions/{sid}/start")
        self.assertEqual(start.status_code, 200, start.text)
        return sid

    def test_private_session_blocks_unenrolled_student(self):
        sid = self._create_and_start_session(allow_link_join=False)
        self.login("student@college.edu", "password123")

        ctx = self.client.get(f"/api/v1/exam-sessions/{sid}/student-context")
        self.assertEqual(ctx.status_code, 403)

        join_res = self.client.post(f"/api/v1/exam-sessions/{sid}/join")
        self.assertEqual(join_res.status_code, 403)

    def test_link_join_with_code_auto_enrolls_student(self):
        sid = self._create_and_start_session(
            allow_link_join=True, join_code="CS101-2026"
        )
        self.login("student@college.edu", "password123")

        ctx = self.client.get(f"/api/v1/exam-sessions/{sid}/student-context")
        self.assertEqual(ctx.status_code, 200, ctx.text)
        body = ctx.json()
        self.assertTrue(body["session"]["allow_link_join"])
        self.assertTrue(body["session"]["requires_join_code"])
        self.assertNotIn("join_code", body["session"])
        self.assertTrue(body["actions"]["can_join"])
        self.assertTrue(body["actions"]["can_acknowledge_notice"])

        # Acknowledge notice before joining
        ack = self.client.post(
            f"/api/v1/exam-sessions/{sid}/monitoring-notice-acknowledgement",
            json={"notice_version": "1"},
        )
        self.assertEqual(ack.status_code, 200, ack.text)

        # Missing or wrong join code is rejected
        bad_join = self.client.post(
            f"/api/v1/exam-sessions/{sid}/join",
            json={"join_code": "WRONG"},
        )
        self.assertEqual(bad_join.status_code, 403)
        self.assertEqual(bad_join.json()["error"]["code"], "invalid_join_code")

        # Valid code (case-insensitive) auto-enrolls and joins
        ok_join = self.client.post(
            f"/api/v1/exam-sessions/{sid}/join",
            json={"join_code": "cs101-2026"},
        )
        self.assertEqual(ok_join.status_code, 200, ok_join.text)
        self.assertEqual(ok_join.json()["join_status"], "joined")

    def test_open_link_join_without_code(self):
        sid = self._create_and_start_session(
            allow_link_join=True, join_code=None
        )
        self.login("student@college.edu", "password123")

        join_res = self.client.post(f"/api/v1/exam-sessions/{sid}/join")
        self.assertEqual(join_res.status_code, 200, join_res.text)
        self.assertEqual(join_res.json()["join_status"], "joined")


if __name__ == "__main__":
    unittest.main()
