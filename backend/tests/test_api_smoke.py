"""Minimal API smoke test using FastAPI's TestClient."""

import unittest

from fastapi.testclient import TestClient

from api.main import app


class ApiSmokeTests(unittest.TestCase):
    def test_health_endpoint(self):
        client = TestClient(app)
        response = client.get("/api/v1/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json().get("status"), "ok")
        self.assertEqual(
            response.json().get("application"),
            "Online Exam Monitoring Platform",
        )


if __name__ == "__main__":
    unittest.main()
