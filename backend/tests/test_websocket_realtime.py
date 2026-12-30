"""Integration tests for the real-time monitoring WebSocket route."""

import unittest

from starlette.websockets import WebSocketDisconnect

from tests.api_integration_support import (
    ApiIntegrationTestBase,
    seed_supervisor_assignment,
    seed_user,
)
from tests.test_monitoring_frame_api import make_jpeg_bytes


class MonitoringWebSocketTests(ApiIntegrationTestBase, unittest.TestCase):
    def setUp(self):
        super().setUp()
        session = self.session_factory()
        self.admin = seed_user(
            session, email="admin@example.com", password="password123",
            role="administrator",
        )
        self.supervisor = seed_user(
            session, email="supervisor@example.com", password="password123",
            role="supervisor",
        )
        self.student = seed_user(
            session, email="student@example.com", password="password123",
            role="student",
        )
        session.close()

        self.login("admin@example.com", "password123")
        response = self.client.post(
            "/api/v1/exams",
            json={
                "title": "WebSocket Exam",
                "description": None,
                "scheduled_start": None,
                "scheduled_end": None,
                "duration_minutes": 30,
                "status": "draft",
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        exam_id = response.json()["id"]
        publish = self.client.patch(
            f"/api/v1/exams/{exam_id}",
            json={"status": "published"},
        )
        self.assertEqual(publish.status_code, 200, publish.text)
        response = self.client.post(
            "/api/v1/exam-sessions",
            json={
                "exam_id": exam_id,
                "scheduled_start": "2025-01-01T00:00:00Z",
                "scheduled_end": "2027-12-31T23:59:59Z",
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.exam_session_id = response.json()["id"]
        response = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/participants",
            json={"student_id": self.student.id},
        )
        self.assertEqual(response.status_code, 201, response.text)
        fixture = self.session_factory()
        seed_supervisor_assignment(
            fixture,
            exam_session_id=self.exam_session_id,
            supervisor_id=self.supervisor.id,
        )
        fixture.close()
        self.login("admin@example.com", "password123")
        start = self.client.post(
            f"/api/v1/exam-sessions/{self.exam_session_id}/start"
        )
        self.assertEqual(start.status_code, 200, start.text)

        self.supervisor_token = self.login(
            "supervisor@example.com", "password123"
        )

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
        self.assertEqual(response.status_code, 201, response.text)
        self.monitoring_session_id = response.json()["monitoring_session"]["id"]

    def test_rejects_missing_and_invalid_tokens(self):
        for url in (
            "/api/v1/ws",
            "/api/v1/ws?token=not-a-valid-token",
        ):
            with self.assertRaises(WebSocketDisconnect) as context:
                with self.client.websocket_connect(url) as websocket:
                    websocket.receive_json()
            self.assertEqual(context.exception.code, 4401)

    def test_rejects_revoked_session_token(self):
        self.client.headers["Authorization"] = (
            f"Bearer {self.supervisor_token}"
        )
        response = self.client.post("/api/v1/auth/logout")
        self.assertEqual(response.status_code, 204, response.text)
        with self.assertRaises(WebSocketDisconnect) as context:
            with self.client.websocket_connect(
                f"/api/v1/ws?token={self.supervisor_token}"
            ) as websocket:
                websocket.receive_json()
        self.assertEqual(context.exception.code, 4401)

    def test_subscribe_and_receive_realtime_updates(self):
        with self.client.websocket_connect(
            f"/api/v1/ws?token={self.supervisor_token}"
        ) as websocket:
            websocket.send_json(
                {
                    "action": "subscribe",
                    "channel": f"monitoring:{self.monitoring_session_id}",
                }
            )
            self.assertEqual(
                websocket.receive_json(),
                {
                    "type": "subscribed",
                    "channel": f"monitoring:{self.monitoring_session_id}",
                },
            )

            websocket.send_json({"action": "ping"})
            self.assertEqual(websocket.receive_json(), {"type": "pong"})

            response = self.client.post(
                f"/api/v1/monitoring-sessions/{self.monitoring_session_id}/frame",
                files={
                    "frame": (
                        "frame.jpg",
                        make_jpeg_bytes(),
                        "image/jpeg",
                    )
                },
            )
            self.assertEqual(response.status_code, 200, response.text)
            message = websocket.receive_json()
            self.assertEqual(message["type"], "frame_observed")
            self.assertEqual(
                message["monitoring_session_id"],
                self.monitoring_session_id,
            )

    def test_first_message_auth_and_channel_authorization(self):
        session = self.session_factory()
        other_student = seed_user(
            session, email="other_student@example.com", password="password123",
            role="student",
        )
        unassigned_supervisor = seed_user(
            session, email="other_sup@example.com", password="password123",
            role="supervisor",
        )
        session.close()

        other_student_token = self.login(
            "other_student@example.com", "password123"
        )
        unassigned_sup_token = self.login(
            "other_sup@example.com", "password123"
        )
        owner_student_token = self.login(
            "student@example.com", "password123"
        )

        # First-message auth succeeds and forbids subscribing to another student's channel
        with self.client.websocket_connect("/api/v1/ws") as websocket:
            websocket.send_json({"action": "auth", "token": other_student_token})
            self.assertEqual(websocket.receive_json(), {"type": "authenticated"})

            websocket.send_json(
                {
                    "action": "subscribe",
                    "channel": f"monitoring:{self.monitoring_session_id}",
                }
            )
            self.assertEqual(
                websocket.receive_json(),
                {"type": "error", "detail": "forbidden"},
            )

            websocket.send_json(
                {
                    "action": "subscribe",
                    "channel": f"exam-session:{self.exam_session_id}",
                }
            )
            self.assertEqual(
                websocket.receive_json(),
                {"type": "error", "detail": "forbidden"},
            )

        # Unassigned supervisor cannot subscribe to unassigned session channels
        with self.client.websocket_connect(
            f"/api/v1/ws?token={unassigned_sup_token}"
        ) as websocket:
            websocket.send_json(
                {
                    "action": "subscribe",
                    "channel": f"monitoring:{self.monitoring_session_id}",
                }
            )
            self.assertEqual(
                websocket.receive_json(),
                {"type": "error", "detail": "forbidden"},
            )

        # Supervisor cannot inject live_frame on student's monitoring channel
        with self.client.websocket_connect(
            f"/api/v1/ws?token={self.supervisor_token}"
        ) as websocket:
            websocket.send_json(
                {
                    "action": "live_frame",
                    "channel": f"monitoring:{self.monitoring_session_id}",
                    "frame": "data:image/jpeg;base64,/9j/4AAQSkZJRg==",
                }
            )
            self.assertEqual(
                websocket.receive_json(),
                {"type": "error", "detail": "forbidden"},
            )

        # Owner student can subscribe to own monitoring channel
        with self.client.websocket_connect("/api/v1/ws") as websocket:
            websocket.send_json({"action": "auth", "token": owner_student_token})
            self.assertEqual(websocket.receive_json(), {"type": "authenticated"})
            websocket.send_json(
                {
                    "action": "subscribe",
                    "channel": f"monitoring:{self.monitoring_session_id}",
                }
            )
            self.assertEqual(
                websocket.receive_json(),
                {
                    "type": "subscribed",
                    "channel": f"monitoring:{self.monitoring_session_id}",
                },
            )

    def test_relays_webrtc_signaling_between_student_and_supervisor(self):
        channel = f"monitoring:{self.monitoring_session_id}"
        student_token = self.login("student@example.com", "password123")

        with self.client.websocket_connect(
            f"/api/v1/ws?token={student_token}"
        ) as student_ws, self.client.websocket_connect(
            f"/api/v1/ws?token={self.supervisor_token}"
        ) as supervisor_ws:
            student_ws.send_json({"action": "subscribe", "channel": channel})
            self.assertEqual(student_ws.receive_json()["type"], "subscribed")
            supervisor_ws.send_json({"action": "subscribe", "channel": channel})
            self.assertEqual(supervisor_ws.receive_json()["type"], "subscribed")

            supervisor_ws.send_json(
                {
                    "action": "webrtc_request",
                    "channel": channel,
                    "peer_id": "viewer-1",
                }
            )
            request = student_ws.receive_json()
            self.assertEqual(request["type"], "webrtc_request")
            self.assertEqual(request["peer_id"], "viewer-1")

            student_ws.send_json(
                {
                    "action": "webrtc_signal",
                    "channel": channel,
                    "peer_id": "viewer-1",
                    "kind": "offer",
                    "sdp": "v=0 offer",
                }
            )
            offer = supervisor_ws.receive_json()
            self.assertEqual(offer["type"], "webrtc_signal")
            self.assertEqual(offer["kind"], "offer")
            self.assertEqual(offer["sdp"], "v=0 offer")

            supervisor_ws.send_json(
                {
                    "action": "webrtc_signal",
                    "channel": channel,
                    "peer_id": "viewer-1",
                    "kind": "answer",
                    "sdp": "v=0 answer",
                }
            )
            answer = student_ws.receive_json()
            self.assertEqual(answer["kind"], "answer")
            self.assertEqual(answer["sdp"], "v=0 answer")

            # A student may not ask for a stream or send an answer.
            student_ws.send_json(
                {"action": "webrtc_request", "channel": channel, "peer_id": "viewer-1"}
            )
            self.assertEqual(
                student_ws.receive_json(), {"type": "error", "detail": "forbidden"}
            )
            student_ws.send_json(
                {
                    "action": "webrtc_signal",
                    "channel": channel,
                    "peer_id": "viewer-1",
                    "kind": "answer",
                    "sdp": "v=0 answer",
                }
            )
            self.assertEqual(
                student_ws.receive_json(),
                {"type": "error", "detail": "invalid message"},
            )

    def test_rejects_missing_query_auth_handshake(self):
        with self.assertRaises(WebSocketDisconnect) as context:
            with self.client.websocket_connect("/api/v1/ws") as websocket:
                websocket.send_json({"action": "subscribe", "channel": "monitoring:abc"})
                websocket.receive_json()
        self.assertEqual(context.exception.code, 4401)


if __name__ == "__main__":
    unittest.main()
