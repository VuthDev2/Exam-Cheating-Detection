"""Stage 8.5-B: production configuration validation tests."""

import os
import unittest

from api.config import Settings, validate_settings
from api.main import create_app


class ProductionConfigTests(unittest.TestCase):

    def test_missing_production_jwt_secret_fails(self):
        settings = Settings(environment="production", jwt_secret="")
        with self.assertRaises(ValueError):
            settings.validate()
        with self.assertRaises(ValueError):
            create_app(settings)

    def test_weak_production_jwt_secret_fails(self):
        settings = Settings(
            environment="production", jwt_secret="too-short"
        )
        with self.assertRaises(ValueError):
            validate_settings(settings)
        with self.assertRaises(ValueError):
            create_app(settings)

    def test_valid_production_configuration(self):
        settings = Settings(
            environment="production",
            jwt_secret="a" * 32,
        )
        settings.validate()
        app = create_app(settings)
        self.assertEqual(app.state.settings, settings)

    def test_development_configuration_remains_permissive(self):
        settings = Settings(environment="development", jwt_secret="")
        settings.validate()
        app = create_app(settings)
        self.assertIsNotNone(app)

    def test_multi_worker_environment_is_rejected(self):
        previous = os.environ.get("WEB_CONCURRENCY")
        os.environ["WEB_CONCURRENCY"] = "2"
        try:
            settings = Settings(
                environment="production",
                jwt_secret="a" * 32,
            )
            with self.assertRaises(ValueError):
                settings.validate()
            with self.assertRaises(ValueError):
                create_app(settings)
        finally:
            if previous is None:
                os.environ.pop("WEB_CONCURRENCY", None)
            else:
                os.environ["WEB_CONCURRENCY"] = previous

    def test_multi_worker_command_argument_is_rejected(self):
        previous = os.environ.get("UVICORN_CMD_ARGS")
        os.environ["UVICORN_CMD_ARGS"] = "--workers 4"
        try:
            settings = Settings(
                environment="development", jwt_secret="")
            with self.assertRaises(ValueError):
                settings.validate()
        finally:
            if previous is None:
                os.environ.pop("UVICORN_CMD_ARGS", None)
            else:
                os.environ["UVICORN_CMD_ARGS"] = previous

    def test_production_alias_values(self):
        for environment in ("production", "prod", " Production "):
            settings = Settings(
                environment=environment, jwt_secret="b" * 32
            )
            settings.validate_production()
            settings.validate_production_config()
            settings.validate_config()
            settings.check_production()
            create_app(settings)


if __name__ == "__main__":
    unittest.main()
