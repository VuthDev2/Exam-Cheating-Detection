"""Focused security tests for monitoring frame upload (C6-D)."""

import io
import os
import unittest
from unittest import mock

from PIL import Image

from tests.api_integration_support import (
    ApiIntegrationTestBase,
    seed_supervisor_assignment,
    seed_user,
)


def make_jpeg(width=4, height=4):
    image = Image.new("RGB", (width, height), color=(128, 64, 32))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG")
    return buffer.getvalue()


def make_png():
    image = Image.new("RGB", (4, 4), color=(128, 64, 32))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


class MonitoringFrameSecurityTests(ApiIntegrationTestBase, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.session = self.session_factory()
        self.admin = seed_user(
            self.session, email="admin@example.com", password="password123",
            role="administrator",
        )
        self.supervisor = seed_user(
            self.session, email="sup@example.com", password="password123",
            role="supervisor",
        )
        self.student = seed_user(
            self.session, email="stu@example.com", password="password123",
            role="student",
        )
        self.student_b = seed_user(
            self.session, email="stub@example.com", password="password123",
            role="student",
        )
        self.session.close()

        self.login("admin@example.com", "password123")
        response = self.client.post(
            "/api/v1/exams",
            json={
                "title": "Exam",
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

        self.login("stu@example.com", "password123")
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
        self.monitoring_id = response.json()["monitoring_session"]["id"]
        self.login("stu@example.com", "password123")

    def _upload(self, data, content_type="image/jpeg", filename="frame.jpg"):
        files = {"frame": (filename, io.BytesIO(data), content_type)}
        return self.client.post(
            f"/api/v1/monitoring-sessions/{self.monitoring_id}/frame",
            files=files,
        )

    # --- valid / MIME cases ---

    def test_valid_jpeg_accepted(self):
        jpeg = make_jpeg()
        response = self._upload(jpeg)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["face_count"], 1)

    def test_png_mime_rejected_415(self):
        png = make_png()
        response = self._upload(png, content_type="image/png")
        self.assertEqual(response.status_code, 415)

    def test_png_bytes_declared_jpeg_rejected_400(self):
        png = make_png()
        response = self._upload(png, content_type="image/jpeg")
        self.assertEqual(response.status_code, 400)

    def test_mime_case_and_parameters_accepted(self):
        jpeg = make_jpeg()
        response = self._upload(
            jpeg, content_type="IMAGE/JPEG; charset=utf-8"
        )
        self.assertEqual(response.status_code, 200, response.text)

    def test_unsupported_content_type_rejected_415(self):
        jpeg = make_jpeg()
        response = self._upload(jpeg, content_type="text/plain")
        self.assertEqual(response.status_code, 415)

    def test_octet_stream_content_type_rejected_415(self):
        jpeg = make_jpeg()
        response = self._upload(jpeg, content_type="application/octet-stream")
        self.assertEqual(response.status_code, 415)

    # --- empty / malformed ---

    def test_empty_upload_rejected_400(self):
        response = self._upload(b"")
        self.assertEqual(response.status_code, 400)

    def test_malformed_upload_rejected_400(self):
        response = self._upload(b"not-an-image")
        self.assertEqual(response.status_code, 400)

    # --- size boundary ---

    def test_exact_configured_limit_accepted(self):
        jpeg = make_jpeg()
        from api.config import Settings

        self.app.state.settings = Settings(
            monitoring_frame_max_bytes=len(jpeg),
            jwt_secret="test-jwt-secret-at-least-32-characters",
            environment="development",
        )
        response = self._upload(jpeg)
        self.assertEqual(response.status_code, 200, response.text)

    def test_one_byte_over_limit_rejected_413(self):
        jpeg = make_jpeg()
        from api.config import Settings

        self.app.state.settings = Settings(
            monitoring_frame_max_bytes=len(jpeg) - 1,
            jwt_secret="test-jwt-secret-at-least-32-characters",
            environment="development",
        )
        response = self._upload(jpeg)
        self.assertEqual(response.status_code, 413)

    # --- dimensions / pixel count ---

    def test_excessive_width_rejected_before_decode(self):
        import cv2

        calls = {"n": 0}
        original = cv2.imdecode

        def spy(*args, **kwargs):
            calls["n"] += 1
            return original(*args, **kwargs)

        cv2.imdecode = spy
        try:
            jpeg = make_jpeg(width=4097, height=4)
            response = self._upload(jpeg)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(calls["n"], 0)
        finally:
            cv2.imdecode = original

    def test_excessive_pixel_count_rejected_before_decode(self):
        import cv2

        calls = {"n": 0}
        original = cv2.imdecode

        def spy(*args, **kwargs):
            calls["n"] += 1
            return original(*args, **kwargs)

        cv2.imdecode = spy
        try:
            # 4096 x 4096 is allowed; 4096 x 4097 exceeds pixel count and height
            jpeg = make_jpeg(width=4096, height=4097)
            response = self._upload(jpeg)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(calls["n"], 0)
        finally:
            cv2.imdecode = original

    # --- oversized never reaches cv2 or worker ---

    def test_oversized_never_reaches_cv2_or_worker(self):
        import cv2

        cv_calls = {"n": 0}
        original_cv = cv2.imdecode

        def cv_spy(*args, **kwargs):
            cv_calls["n"] += 1
            return original_cv(*args, **kwargs)

        cv2.imdecode = cv_spy

        worker = self.app.state.worker_registry.get(self.monitoring_id)
        worker_calls = {"n": 0}
        original_submit = worker.submit_frame

        def worker_spy(frame):
            worker_calls["n"] += 1
            return original_submit(frame)

        worker.submit_frame = worker_spy

        from api.config import Settings

        self.app.state.settings = Settings(
            monitoring_frame_max_bytes=10,
            jwt_secret="test-jwt-secret-at-least-32-characters",
            environment="development",
        )

        try:
            response = self._upload(b"x" * 100)
            self.assertEqual(response.status_code, 413)
            self.assertEqual(cv_calls["n"], 0)
            self.assertEqual(worker_calls["n"], 0)
        finally:
            cv2.imdecode = original_cv
            worker.submit_frame = original_submit

    # --- worker / authorization ---

    def test_missing_worker_returns_503(self):
        self.app.state.worker_registry._workers.pop(
            self.monitoring_id, None
        )
        jpeg = make_jpeg()
        response = self._upload(jpeg)
        self.assertEqual(response.status_code, 503)

    def test_student_other_returns_403(self):
        self.login("stub@example.com", "password123")
        jpeg = make_jpeg()
        response = self._upload(jpeg)
        self.assertEqual(response.status_code, 403)

    def test_supervisor_unmanaged_returns_403(self):
        # create a second supervisor and exam under them is complex;
        # verify a supervisor with no managed exam is rejected.
        self.session = self.session_factory()
        from tests.api_integration_support import seed_user

        sup_b = seed_user(
            self.session, email="supb@example.com", password="password123",
            role="supervisor",
        )
        self.session.close()
        self.login("supb@example.com", "password123")
        jpeg = make_jpeg()
        response = self._upload(jpeg)
        self.assertEqual(response.status_code, 403)

    def test_unauthenticated_returns_401_or_403(self):
        jpeg = make_jpeg()
        self.client.headers.pop("Authorization", None)
        response = self._upload(jpeg)
        self.assertIn(response.status_code, (401, 403))

    def test_generic_503_processing_error(self):
        worker = self.app.state.worker_registry.get(self.monitoring_id)

        def boom(frame):
            raise RuntimeError("secret internal detail")

        worker.submit_frame = boom
        jpeg = make_jpeg()
        response = self._upload(jpeg)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("secret internal detail", response.text)
        self.assertNotIn("RuntimeError", response.text)

    # --- body guard envelope ---

    def test_413_uses_standard_envelope(self):
        from api.config import Settings

        self.app.state.settings = Settings(
            monitoring_frame_max_bytes=10,
            jwt_secret="test-jwt-secret-at-least-32-characters",
            environment="development",
        )
        response = self._upload(b"x" * 100)
        self.assertEqual(response.status_code, 413)
        body = response.json()
        self.assertIn("error", body)
        self.assertEqual(body["error"]["code"], "payload_too_large")

    # --- chunked request handling ---

    def test_chunked_request_accepted(self):
        jpeg = make_jpeg()
        boundary = "----chunkboundary"
        parts = []
        parts.append(f"--{boundary}\r\n".encode())
        parts.append(
            b'Content-Disposition: form-data; name="frame"; '
            b'filename="frame.jpg"\r\n'
        )
        parts.append(b"Content-Type: image/jpeg\r\n\r\n")
        parts.append(jpeg)
        parts.append(f"\r\n--{boundary}--\r\n".encode())
        body = b"".join(parts)
        headers = {
            "Content-Type": (
                f"multipart/form-data; boundary={boundary}"
            ),
            "Transfer-Encoding": "chunked",
        }
        response = self.client.post(
            f"/api/v1/monitoring-sessions/{self.monitoring_id}/frame",
            content=body,
            headers=headers,
        )
        self.assertEqual(response.status_code, 200, response.text)

    # --- unrelated route unaffected ---

    def test_unrelated_route_unaffected_by_guard(self):
        # Large body to an unrelated route should not be blocked by guard.
        response = self.client.post(
            "/api/v1/health", content=b"x" * 100000
        )
        # health is GET; POST may be 405, but not 413 from guard.
        self.assertNotEqual(response.status_code, 413)


class MonitoringFrameConfigTests(unittest.TestCase):
    def test_default_limit_is_2_mib(self):
        from api.config import Settings

        settings = Settings(
            jwt_secret="test-jwt-secret-at-least-32-characters",
            environment="development",
        )
        self.assertEqual(settings.monitoring_frame_max_bytes, 2 * 1024 * 1024)

    def test_custom_env_value(self):
        os.environ["MONITORING_FRAME_MAX_BYTES"] = "12345"
        try:
            from api.config import Settings

            settings = Settings.from_env()
            self.assertEqual(settings.monitoring_frame_max_bytes, 12345)
        finally:
            del os.environ["MONITORING_FRAME_MAX_BYTES"]

    def test_invalid_zero_negative_rejected(self):
        from api.config import Settings

        for value in (0, -1, -100):
            settings = Settings(
                monitoring_frame_max_bytes=value,
                jwt_secret="test-jwt-secret-at-least-32-characters",
                environment="development",
            )
            with self.assertRaises(ValueError):
                settings.validate()

    def test_invalid_type_rejected(self):
        from api.config import Settings

        settings = Settings(
            monitoring_frame_max_bytes="abc",
            jwt_secret="test-jwt-secret-at-least-32-characters",
            environment="development",
        )
        with self.assertRaises(ValueError):
            settings.validate()


if __name__ == "__main__":
    unittest.main()
