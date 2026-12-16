"""Stage 8.4-B: API foundation tests.

Camera-free and database-server-free. Covers settings parsing,
common error envelopes, CORS defaults, app factory, lifespan
shutdown disposal, and locked database session-factory creation.
"""

import os
import threading
import unittest
from dataclasses import FrozenInstanceError
from unittest.mock import MagicMock, patch

import api.dependencies as dependencies
from api.config import Settings
from api.database import DatabaseNotConfiguredError
from api.errors import APIError
from api.main import create_app
from fastapi import Body, HTTPException
from tests.api_client import asgi_lifespan, asgi_request


class SettingsTests(unittest.TestCase):

    def test_defaults_include_no_cors_origins(self):
        settings = Settings()
        self.assertEqual(settings.cors_allowed_origins, ())
        self.assertEqual(settings.api_prefix, "/api/v1")
        self.assertFalse(settings.debug)

    def test_from_env_parses_cors_origin_list(self):
        with patch.dict(
            os.environ,
            {
                "CORS_ALLOWED_ORIGINS": (
                    "https://app.example.test, "
                    "https://admin.example.test ,, "
                ),
            },
            clear=False,
        ):
            settings = Settings.from_env()
        self.assertEqual(
            settings.cors_allowed_origins,
            ("https://app.example.test", "https://admin.example.test"),
        )

    def test_from_env_blank_cors_value_means_no_origins(self):
        with patch.dict(
            os.environ,
            {"CORS_ALLOWED_ORIGINS": " ,  , "},
            clear=False,
        ):
            settings = Settings.from_env()
        self.assertEqual(settings.cors_allowed_origins, ())

    def test_settings_are_frozen(self):
        settings = Settings()
        with self.assertRaises(FrozenInstanceError):
            settings.app_name = "Changed"


class FoundationAppTestCase(unittest.TestCase):

    def setUp(self):
        self.app = create_app(
            Settings(app_name="Foundation Test API", api_prefix="/api/v1")
        )

        @self.app.get("/api/v1/_test/http-error")
        def http_error():
            raise HTTPException(status_code=404, detail="Missing thing.")

        @self.app.get("/api/v1/_test/validation")
        def validation(limit: int):
            return {"limit": limit}

        @self.app.get("/api/v1/_test/api-error")
        def api_error():
            raise APIError(
                status_code=409,
                code="duplicate_email",
                message="Email already exists.",
                details={"field": "email"},
            )

        @self.app.get("/api/v1/_test/database-error")
        def database_error():
            raise DatabaseNotConfiguredError(
                "DATABASE_URL is missing SECRET_VALUE")

        @self.app.get("/api/v1/_test/unexpected-error")
        def unexpected_error():
            raise RuntimeError("SECRET_PASSWORD leaked")

        @self.app.post("/api/v1/_test/echo")
        def echo(payload: dict = Body(...), note: str = ""):
            return {"payload": payload, "note": note}


class HealthAndAppFactoryTests(FoundationAppTestCase):

    def test_health_uses_app_settings(self):
        response = asgi_request(self.app, "GET", "/api/v1/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"status": "ok", "application": "Foundation Test API"},
        )

    def test_custom_api_prefix_moves_health_route(self):
        app = create_app(Settings(api_prefix="/api/v2"))
        response = asgi_request(app, "GET", "/api/v2/health")
        self.assertEqual(response.status_code, 200)
        old = asgi_request(app, "GET", "/api/v1/health")
        self.assertEqual(old.status_code, 404)
        self.assertEqual(old.json()["error"]["code"], "not_found")

    def test_asgi_helper_sends_json_body_and_query(self):
        response = asgi_request(
            self.app,
            "POST",
            "/api/v1/_test/echo?note=hello",
            json_body={"answer": 42},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"payload": {"answer": 42}, "note": "hello"},
        )
        self.assertIsNone(response.server_exception)


class ErrorEnvelopeTests(FoundationAppTestCase):

    def test_api_error_uses_common_envelope(self):
        response = asgi_request(
            self.app, "GET", "/api/v1/_test/api-error")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.json(),
            {
                "error": {
                    "code": "duplicate_email",
                    "message": "Email already exists.",
                    "details": {"field": "email"},
                }
            },
        )

    def test_validation_error_uses_common_envelope(self):
        response = asgi_request(
            self.app, "GET", "/api/v1/_test/validation")
        self.assertEqual(response.status_code, 422)
        payload = response.json()["error"]
        self.assertEqual(payload["code"], "validation_error")
        self.assertEqual(payload["message"], "Request validation failed.")
        self.assertIsInstance(payload["details"], list)
        self.assertEqual(payload["details"][0]["loc"], ["query", "limit"])
        self.assertEqual(payload["details"][0]["type"], "missing")

    def test_http_exception_uses_common_envelope(self):
        response = asgi_request(
            self.app, "GET", "/api/v1/_test/http-error")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json(),
            {
                "error": {
                    "code": "not_found",
                    "message": "Missing thing.",
                    "details": None,
                }
            },
        )

    def test_method_not_allowed_uses_common_envelope(self):
        response = asgi_request(self.app, "POST", "/api/v1/health")
        self.assertEqual(response.status_code, 405)
        self.assertEqual(
            response.json()["error"]["code"], "method_not_allowed")

    def test_database_not_configured_returns_503_without_leaking_detail(self):
        response = asgi_request(
            self.app, "GET", "/api/v1/_test/database-error")
        self.assertEqual(response.status_code, 503)
        payload = response.json()["error"]
        self.assertEqual(payload["code"], "database_not_configured")
        self.assertEqual(payload["message"], "Database is not configured.")
        self.assertIsNone(payload["details"])
        self.assertNotIn("SECRET_VALUE", response.body.decode("utf-8"))

    def test_unexpected_error_returns_500_without_leaking_detail(self):
        with patch("api.errors.logger.exception") as logger:
            response = asgi_request(
                self.app, "GET", "/api/v1/_test/unexpected-error")
        self.assertEqual(response.status_code, 500)
        payload = response.json()["error"]
        self.assertEqual(payload["code"], "internal_error")
        self.assertEqual(
            payload["message"], "An internal server error occurred.")
        self.assertIsNone(payload["details"])
        self.assertNotIn("SECRET_PASSWORD", response.body.decode("utf-8"))
        self.assertIsInstance(response.server_exception, RuntimeError)
        logger.assert_called_once()


class CorsTests(unittest.TestCase):

    def test_default_app_has_no_cors_headers(self):
        app = create_app(Settings())
        response = asgi_request(
            app,
            "OPTIONS",
            "/api/v1/health",
            headers={
                "origin": "https://allowed.example.test",
                "access-control-request-method": "GET",
            },
        )
        self.assertNotIn("access-control-allow-origin", response.headers)

    def test_configured_origin_allows_preflight(self):
        app = create_app(
            Settings(cors_allowed_origins=("https://allowed.example.test",))
        )
        response = asgi_request(
            app,
            "OPTIONS",
            "/api/v1/health",
            headers={
                "origin": "https://allowed.example.test",
                "access-control-request-method": "GET",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.headers["access-control-allow-origin"],
            "https://allowed.example.test",
        )
        self.assertNotEqual(
            response.headers.get("access-control-allow-credentials"),
            "true",
        )

    def test_unlisted_origin_is_rejected_by_preflight(self):
        app = create_app(
            Settings(cors_allowed_origins=("https://allowed.example.test",))
        )
        response = asgi_request(
            app,
            "OPTIONS",
            "/api/v1/health",
            headers={
                "origin": "https://blocked.example.test",
                "access-control-request-method": "GET",
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("access-control-allow-origin", response.headers)


class LifespanAndDatabaseTests(unittest.TestCase):

    def setUp(self):
        self._original_engine = dependencies._engine
        self._original_factory = dependencies._session_factory
        dependencies._engine = None
        dependencies._session_factory = None

    def tearDown(self):
        dependencies._engine = self._original_engine
        dependencies._session_factory = self._original_factory

    def test_shutdown_database_disposes_engine_once(self):
        engine = MagicMock()
        factory = MagicMock()
        dependencies._engine = engine
        dependencies._session_factory = factory

        dependencies.shutdown_database()

        engine.dispose.assert_called_once_with()
        self.assertIsNone(dependencies._engine)
        self.assertIsNone(dependencies._session_factory)
        dependencies.shutdown_database()
        engine.dispose.assert_called_once_with()

    def test_shutdown_database_survives_dispose_failure(self):
        engine = MagicMock()
        engine.dispose.side_effect = RuntimeError("dispose failed")
        dependencies._engine = engine
        dependencies._session_factory = MagicMock()

        with patch("builtins.print") as output:
            dependencies.shutdown_database()

        self.assertIsNone(dependencies._engine)
        self.assertIsNone(dependencies._session_factory)
        self.assertIn("engine.dispose", output.call_args[0][0])

    def test_lifespan_disposes_database_on_shutdown(self):
        engine = MagicMock()
        factory = MagicMock()
        dependencies._engine = engine
        dependencies._session_factory = factory
        observed = {}

        def during():
            observed["alive"] = not engine.dispose.called
            observed["factory"] = dependencies._session_factory

        asgi_lifespan(create_app(Settings()), during=during)

        self.assertTrue(observed["alive"])
        self.assertIs(observed["factory"], factory)
        engine.dispose.assert_called_once_with()
        self.assertIsNone(dependencies._engine)
        self.assertIsNone(dependencies._session_factory)

    def test_get_session_factory_returns_cached_factory(self):
        sentinel = MagicMock()
        dependencies._session_factory = sentinel
        with patch(
            "api.dependencies.make_engine",
            side_effect=AssertionError("must not build"),
        ):
            self.assertIs(dependencies._get_session_factory(), sentinel)

    def test_get_session_factory_builds_once_under_concurrency(self):
        engine = MagicMock()
        created_engines = []
        created_factories = []
        build_started = threading.Event()
        second_started = threading.Event()
        release_build = threading.Event()
        results = {}

        def slow_make_engine():
            build_started.set()
            release_build.wait(timeout=10)
            created_engines.append(engine)
            return engine

        def make_factory(built_engine):
            factory = MagicMock()
            created_factories.append((built_engine, factory))
            return factory

        def first():
            results["first"] = dependencies._get_session_factory()

        def second():
            second_started.set()
            results["second"] = dependencies._get_session_factory()

        with patch(
            "api.dependencies.make_engine", slow_make_engine
        ), patch(
            "api.dependencies.make_session_factory", make_factory
        ):
            first_thread = threading.Thread(target=first)
            second_thread = threading.Thread(target=second)
            first_thread.start()
            self.assertTrue(build_started.wait(timeout=5))
            second_thread.start()
            self.assertTrue(second_started.wait(timeout=5))
            release_build.set()
            first_thread.join(timeout=5)
            second_thread.join(timeout=5)

        self.assertFalse(first_thread.is_alive())
        self.assertFalse(second_thread.is_alive())
        self.assertEqual(len(created_engines), 1)
        self.assertEqual(len(created_factories), 1)
        self.assertIs(
            results["first"], created_factories[0][1])
        self.assertIs(
            results["second"], created_factories[0][1])
        self.assertIs(dependencies._engine, engine)


if __name__ == "__main__":
    unittest.main()
