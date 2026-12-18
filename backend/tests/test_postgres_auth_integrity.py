"""Opt-in PostgreSQL authentication integrity tests.

These tests run only when POSTGRES_TEST_DATABASE_URL is configured,
validated, and ALLOW_DESTRUCTIVE_POSTGRES_TESTS is enabled.
"""

import threading
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from api.config import Settings
import api.dependencies as dependencies
from api.main import create_app
from api.models import AuthSession, Base, LoginAttempt, User
from api.models.base import Base as ModelBase
from api.security import create_access_token, hash_password
from tests.api_client import asgi_request
from tests.postgres_test_support import (
    apply_postgres_migrations,
    make_postgres_engine,
    make_postgres_session_factory,
    postgres_test_status,
    validate_postgres_test_url,
)

import api.models  # noqa: F401

READY, REASON, TEST_URL = postgres_test_status()

SECRET = "test-jwt-secret-0123456789abcdef0123456789abcdef"


@unittest.skipUnless(READY, REASON)
class PostgresAuthIntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.database_url = validate_postgres_test_url(TEST_URL)
        apply_postgres_migrations(cls.database_url)
        cls.engine = make_postgres_engine(cls.database_url)
        cls.Session = make_postgres_session_factory(cls.engine)

    @classmethod
    def tearDownClass(cls):
        engine = getattr(cls, "engine", None)
        if engine is not None:
            engine.dispose()

    def setUp(self):
        self.user_ids = []
        self.emails = []
        self._orig_engine = dependencies._engine
        self._orig_factory = dependencies._session_factory
        dependencies._engine = None
        dependencies._session_factory = self.Session

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory

        session = self.Session()
        try:
            for user_id in self.user_ids:
                session.query(AuthSession).filter(
                    AuthSession.user_id == user_id
                ).delete(synchronize_session=False)
                session.query(User).filter(
                    User.id == user_id
                ).delete(synchronize_session=False)
            for email in self.emails:
                account_key = "account:" + email.strip().lower()
                session.query(LoginAttempt).filter(
                    LoginAttempt.key == account_key
                ).delete(synchronize_session=False)
            session.query(LoginAttempt).filter(
                LoginAttempt.key == "ip:testclient"
            ).delete(synchronize_session=False)
            session.commit()
        except Exception:
            session.rollback()
        finally:
            session.close()

    def _make_user(self, email="student@example.com", password="password123"):
        user_id = str(uuid.uuid4())
        session = self.Session()
        session.add(
            User(
                id=user_id,
                email=email,
                full_name="Student",
                password_hash=hash_password(password),
                role="student",
                status="active",
            )
        )
        session.commit()
        session.close()
        self.user_ids.append(user_id)
        self.emails.append(email)
        return user_id

    def _login_app(self, max_attempts=2, window=60):
        return create_app(
            Settings(
                app_name="Postgres Auth Test API",
                api_prefix="/api/v1",
                jwt_secret=SECRET,
                login_rate_limit_window_seconds=window,
                login_rate_limit_max_attempts_per_ip=100,
                login_rate_limit_max_attempts_per_account=max_attempts,
            )
        )

    def _login(self, app, email, password):
        return asgi_request(
            app,
            "POST",
            "/api/v1/auth/login",
            json_body={"email": email, "password": password},
        )

    def test_login_rate_limit_attempts_are_persisted(self):
        email = f"persist-{uuid.uuid4()}@example.com"
        self._make_user(email=email)
        app = self._login_app()

        self.assertEqual(
            self._login(app, email, "wrong").status_code, 401)
        self.assertEqual(
            self._login(app, email, "wrong").status_code, 401)
        self.assertEqual(
            self._login(app, email, "wrong").status_code, 429)

        session = self.Session()
        account_key = "account:" + email.strip().lower()
        count = session.query(LoginAttempt).filter(
            LoginAttempt.key == account_key
        ).count()
        session.close()
        self.assertGreaterEqual(count, 2)

    def test_rate_limit_window_expires_old_attempts(self):
        email = f"window-{uuid.uuid4()}@example.com"
        self._make_user(email=email)
        app = self._login_app(window=60)

        # Insert one stale attempt outside the active window.
        session = self.Session()
        account_key = "account:" + email.strip().lower()
        old_time = datetime.now(timezone.utc) - timedelta(seconds=120)
        session.add(LoginAttempt(key=account_key, created_at=old_time))
        session.commit()
        session.close()

        response = self._login(app, email, "wrong")
        self.assertEqual(response.status_code, 401)

    def test_successful_login_clears_account_failures(self):
        email = f"clear-{uuid.uuid4()}@example.com"
        self._make_user(email=email)
        app = self._login_app()

        self.assertEqual(
            self._login(app, email, "wrong").status_code, 401)
        self.assertEqual(
            self._login(app, email, "password123").status_code, 200)

        session = self.Session()
        account_key = "account:" + email.strip().lower()
        count = session.query(LoginAttempt).filter(
            LoginAttempt.key == account_key
        ).count()
        session.close()
        self.assertEqual(count, 0)

        # The counter was reset, so one more failure is allowed.
        self.assertEqual(
            self._login(app, email, "wrong").status_code, 401)

    def test_auth_session_is_created_and_persisted(self):
        email = f"session-{uuid.uuid4()}@example.com"
        user_id = self._make_user(email=email)
        app = create_app(
            Settings(
                app_name="Postgres Auth Test API",
                api_prefix="/api/v1",
                jwt_secret=SECRET,
            )
        )

        response = self._login(app, email, "password123")
        self.assertEqual(response.status_code, 200)
        token = response.json()["access_token"]

        session = self.Session()
        sessions = session.query(AuthSession).filter(
            AuthSession.user_id == user_id
        ).all()
        self.assertEqual(len(sessions), 1)
        self.assertIsNone(sessions[0].revoked_at)
        self.assertGreater(
            sessions[0].expires_at, datetime.now(timezone.utc))
        session.close()

        me = asgi_request(
            app,
            "GET",
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer " + token},
        )
        self.assertEqual(me.status_code, 200)

    def test_revoke_one_session_leaves_others_active(self):
        email = f"revoke-one-{uuid.uuid4()}@example.com"
        self._make_user(email=email)
        app = create_app(
            Settings(
                app_name="Postgres Auth Test API",
                api_prefix="/api/v1",
                jwt_secret=SECRET,
            )
        )

        first = self._login(app, email, "password123").json()
        second = self._login(app, email, "password123").json()

        revoke = asgi_request(
            app,
            "DELETE",
            f"/api/v1/auth/sessions/{self._session_id(first['access_token'])}",
            headers={"Authorization": "Bearer " + second["access_token"]},
        )
        self.assertEqual(revoke.status_code, 204)

        self.assertEqual(
            asgi_request(
                app,
                "GET",
                "/api/v1/auth/me",
                headers={"Authorization": "Bearer " + first["access_token"]},
            ).status_code,
            401,
        )
        self.assertEqual(
            asgi_request(
                app,
                "GET",
                "/api/v1/auth/me",
                headers={"Authorization": "Bearer " + second["access_token"]},
            ).status_code,
            200,
        )

    def _session_id(self, token):
        import jwt as pyjwt

        payload = pyjwt.decode(
            token,
            SECRET,
            algorithms=["HS256"],
            options={"verify_exp": False},
        )
        return payload["jti"]

    def test_logout_all_revokes_every_session(self):
        email = f"logout-all-{uuid.uuid4()}@example.com"
        self._make_user(email=email)
        app = create_app(
            Settings(
                app_name="Postgres Auth Test API",
                api_prefix="/api/v1",
                jwt_secret=SECRET,
            )
        )

        first = self._login(app, email, "password123").json()
        second = self._login(app, email, "password123").json()

        logout_all = asgi_request(
            app,
            "POST",
            "/api/v1/auth/logout-all",
            headers={"Authorization": "Bearer " + first["access_token"]},
        )
        self.assertEqual(logout_all.status_code, 204)

        for token in (
            first["access_token"],
            second["access_token"],
        ):
            self.assertEqual(
                asgi_request(
                    app,
                    "GET",
                    "/api/v1/auth/me",
                    headers={"Authorization": "Bearer " + token},
                ).status_code,
                401,
            )

    def test_revoked_token_is_rejected(self):
        email = f"revoked-{uuid.uuid4()}@example.com"
        self._make_user(email=email)
        app = create_app(
            Settings(
                app_name="Postgres Auth Test API",
                api_prefix="/api/v1",
                jwt_secret=SECRET,
            )
        )

        data = self._login(app, email, "password123").json()
        token = data["access_token"]
        logout = asgi_request(
            app,
            "POST",
            "/api/v1/auth/logout",
            headers={"Authorization": "Bearer " + token},
        )
        self.assertEqual(logout.status_code, 204)

        me = asgi_request(
            app,
            "GET",
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer " + token},
        )
        self.assertEqual(me.status_code, 401)

    def test_concurrent_logout_is_idempotent(self):
        email = f"concurrent-logout-{uuid.uuid4()}@example.com"
        self._make_user(email=email)
        app = create_app(
            Settings(
                app_name="Postgres Auth Test API",
                api_prefix="/api/v1",
                jwt_secret=SECRET,
            )
        )

        data = self._login(app, email, "password123").json()
        token = data["access_token"]
        results = []
        barrier = threading.Barrier(2)

        def call():
            barrier.wait()
            results.append(
                asgi_request(
                    app,
                    "POST",
                    "/api/v1/auth/logout",
                    headers={"Authorization": "Bearer " + token},
                )
            )

        threads = [threading.Thread(target=call) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5)

        self.assertEqual(len(results), 2)
        for response in results:
            self.assertEqual(response.status_code, 204)

        me = asgi_request(
            app,
            "GET",
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer " + token},
        )
        self.assertEqual(me.status_code, 401)


if __name__ == "__main__":
    unittest.main()
