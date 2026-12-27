"""API integration tests for monitoring frame upload."""

import io
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from PIL import Image

from tests.api_integration_support import (
    ApiIntegrationTestBase,
    seed_supervisor_assignment,
    seed_user,
    FakeWorker,
)


def make_jpeg_bytes():
    image = Image.new("RGB", (4, 4), color=(128, 64, 32))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG")
    return buffer.getvalue()


class MonitoringFrameApiTests(ApiIntegrationTestBase, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.session = self.session_factory()
        self.admin = seed_user(
            self.session, email="admin@example.com", password="password123",
            role="administrator",
        )
        self.supervisor_a = seed_user(
            self.session, email="supervisora@example.com", password="password123",
            role="supervisor",
        )
        self.supervisor_b = seed_user(
            self.session, email="supervisorb@example.com", password="password123",
            role="supervisor",
        )
        self.student_a = seed_user(
            self.session, email="studenta@example.com", password="password123",
            role="student",
        )
        self.student_b = seed_user(
            self.session, email="studentb@example.com", password="password123",
            role="student",
        )
        self.session.close()

        # Exam A session, explicitly assigned to supervisor A.
        self.login("admin@example.com", "password123")
        response = self.client.post(
            "/api/v1/exams",
            json={
                "title": "Exam A",
                "description": None,
                "scheduled_start": None,
                "scheduled_end": None,
                "duration_minutes": 30,
                "status": "draft",
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.exam_a_id = response.json()["id"]
        publish = self.client.patch(
            f"/api/v1/exams/{self.exam_a_id}",
            json={"status": "published"},
        )
        self.assertEqual(publish.status_code, 200, publish.text)

        response = self.client.post(
            "/api/v1/exam-sessions",
            json={
                "exam_id": self.exam_a_id,
                "scheduled_start": "2025-01-01T00:00:00Z",
                "scheduled_end": "2027-12-31T23:59:59Z",
            },
        )
        self.exam_session_a_id = response.json()["id"]
        fixture = self.session_factory()
        seed_supervisor_assignment(
            fixture,
            exam_session_id=self.exam_session_a_id,
            supervisor_id=self.supervisor_a.id,
        )
        fixture.close()

        self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_a_id}/start"
        )

        self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_a_id}/participants",
            json={"student_id": self.student_a.id},
        )

        self.login("studenta@example.com", "password123")
        self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_a_id}/join"
        )

        self.login("studenta@example.com", "password123")
        self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_a_id}/monitoring-notice-acknowledgement",
            json={"notice_version": "1"},
        )

        self.login("studenta@example.com", "password123")
        response = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_a_id}/monitoring-session"
        )
        self.assertEqual(response.status_code, 201)
        self.monitoring_a_id = response.json()["monitoring_session"]["id"]

        # Exam B session, explicitly assigned to supervisor B.
        self.login("admin@example.com", "password123")
        response = self.client.post(
            "/api/v1/exams",
            json={
                "title": "Exam B",
                "description": None,
                "scheduled_start": None,
                "scheduled_end": None,
                "duration_minutes": 30,
                "status": "draft",
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.exam_b_id = response.json()["id"]
        publish = self.client.patch(
            f"/api/v1/exams/{self.exam_b_id}",
            json={"status": "published"},
        )
        self.assertEqual(publish.status_code, 200, publish.text)

        response = self.client.post(
            "/api/v1/exam-sessions",
            json={
                "exam_id": self.exam_b_id,
                "scheduled_start": "2025-01-01T00:00:00Z",
                "scheduled_end": "2027-12-31T23:59:59Z",
            },
        )
        self.exam_session_b_id = response.json()["id"]
        fixture = self.session_factory()
        seed_supervisor_assignment(
            fixture,
            exam_session_id=self.exam_session_b_id,
            supervisor_id=self.supervisor_b.id,
        )
        fixture.close()

        self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_b_id}/start"
        )

        self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_b_id}/participants",
            json={"student_id": self.student_b.id},
        )

        self.login("studentb@example.com", "password123")
        self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_b_id}/join"
        )

    def _upload(self, monitoring_id, data=b"", content_type="image/jpeg",
                filename="frame.jpg", authenticated=True, token=None):
        if not authenticated:
            self.client.headers.pop("Authorization", None)
        elif token is not None:
            self.client.headers.update(
                {"Authorization": f"Bearer {token}"}
            )
        files = {"frame": (filename, io.BytesIO(data), content_type)}
        return self.client.post(
            f"/api/v1/monitoring-sessions/{monitoring_id}/frame",
            files=files,
        )

    def test_frame_upload_success_returns_observations(self):
        self.login("studenta@example.com", "password123")
        jpeg = make_jpeg_bytes()
        response = self._upload(self.monitoring_a_id, data=jpeg)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["face_count"], 1)
        self.assertEqual(body["recorded_events"], [])
        self.assertIn("calibration", body)

    def test_frame_upload_empty_returns_400(self):
        self.login("studenta@example.com", "password123")
        response = self._upload(self.monitoring_a_id, data=b"")
        self.assertEqual(response.status_code, 400)

    def test_frame_upload_invalid_image_returns_400(self):
        self.login("studenta@example.com", "password123")
        response = self._upload(self.monitoring_a_id, data=b"not-an-image")
        self.assertEqual(response.status_code, 400)

    def test_frame_upload_no_worker_returns_503(self):
        self.login("studenta@example.com", "password123")
        # Remove worker from registry while session exists.
        self.app.state.worker_registry._workers.pop(
            self.monitoring_a_id, None
        )
        jpeg = make_jpeg_bytes()
        response = self._upload(self.monitoring_a_id, data=jpeg)
        self.assertEqual(response.status_code, 503)

    def test_frame_upload_student_other_returns_403(self):
        self.login("studentb@example.com", "password123")
        jpeg = make_jpeg_bytes()
        response = self._upload(self.monitoring_a_id, data=jpeg)
        self.assertEqual(response.status_code, 403)

    def test_frame_upload_unauthenticated_returns_401_or_403(self):
        jpeg = make_jpeg_bytes()
        response = self._upload(
            self.monitoring_a_id, data=jpeg, authenticated=False
        )
        self.assertIn(response.status_code, (401, 403))

    def test_frame_upload_supervisor_unmanaged_returns_403(self):
        self.login("supervisorb@example.com", "password123")
        jpeg = make_jpeg_bytes()
        response = self._upload(self.monitoring_a_id, data=jpeg)
        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()
