"""Stage 8.4-D: authentication foundation tests.

Camera-free and database-server-free. Uses in-memory SQLite.
"""

import threading
import unittest
import uuid
from unittest.mock import patch
from datetime import datetime, timedelta, timezone

import jwt as pyjwt
from sqlalchemy import create_engine, event as sa_event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.dependencies as dependencies
from api.config import Settings
from api.main import create_app
from api.models import AuthSession, Base, User
from api.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from tests.api_client import asgi_request

SECRET = "test-jwt-secret-0123456789abcdef0123456789abcdef"


def make_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @sa_event.listens_for(engine, "connect")
    def _fk(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine


class PasswordTests(unittest.TestCase):

    def test_hash_and_verify_success(self):
        hashed = hash_password("secret-password")
        self.assertTrue(verify_password("secret-password", hashed))

    def test_incorrect_password_fails(self):
        hashed = hash_password("secret-password")
        self.assertFalse(verify_password("wrong-password", hashed))

    def test_case_sensitive(self):
        hashed = hash_password("secret")
        self.assertFalse(verify_password("SECRET", hashed))

    def test_hash_is_not_plain_text(self):
        hashed = hash_password("secret")
        self.assertNotEqual(hashed, "secret")
        self.assertTrue(hashed.startswith("$argon2"))

    def test_verify_rejects_bad_inputs(self):
        self.assertFalse(verify_password("x", ""))
        self.assertFalse(verify_password("", "not-a-hash"))
        self.assertFalse(verify_password(None, "hash"))  # type: ignore[arg-type]
        self.assertFalse(verify_password("x", None))  # type: ignore[arg-type]

    def test_hash_rejects_empty(self):
        with self.assertRaises(ValueError):
            hash_password("")


class JwtTests(unittest.TestCase):

    def test_create_and_decode(self):
        token = create_access_token(
            subject="user-123", secret=SECRET, expires_minutes=5)
        payload = decode_access_token(token, secret=SECRET)
        self.assertEqual(payload["sub"], "user-123")
        self.assertIn("iat", payload)
        self.assertIn("exp", payload)

    def test_decode_wrong_secret_fails(self):
        token = create_access_token(subject="user-123", secret=SECRET)
        with self.assertRaises(Exception):
            decode_access_token(token, secret="different-secret")

    def test_decode_malformed_fails(self):
        with self.assertRaises(Exception):
            decode_access_token("not.a.token", secret=SECRET)

    def test_decode_expired_fails(self):
        past = datetime.now(timezone.utc) - timedelta(hours=1)
        token = pyjwt.encode(
            {
                "sub": "user-123",
                "iat": int(past.timestamp()),
                "exp": int(past.timestamp()),
            },
            SECRET,
            algorithm="HS256",
        )
        with self.assertRaises(pyjwt.ExpiredSignatureError):
            decode_access_token(token, secret=SECRET)

    def test_algorithm_allowlist(self):
        with self.assertRaises(ValueError):
            create_access_token(
                subject="user-123", secret=SECRET, algorithm="RS256")
        with self.assertRaises(ValueError):
            decode_access_token("token", secret=SECRET, algorithm="RS256")

    def test_missing_secret_fails(self):
        with self.assertRaises(ValueError):
            create_access_token(subject="user-123", secret="")
        with self.assertRaises(ValueError):
            decode_access_token("token", secret="")


class AuthIntegrationTests(unittest.TestCase):

    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False)
        self.session = self.Session()

        self.user_id = str(uuid.uuid4())
        self.inactive_id = str(uuid.uuid4())
        self.session.add(User(
            id=self.user_id, email="student@example.com",
            full_name="Student", password_hash=hash_password("password123"),
            role="student", status="active"))
        self.session.add(User(
            id=self.inactive_id, email="inactive@example.com",
            full_name="Inactive", password_hash=hash_password("password123"),
            role="student", status="disabled"))
        self.session.commit()
        self.session.close()

        self._orig_engine = dependencies._engine
        self._orig_factory = dependencies._session_factory
        dependencies._engine = None
        dependencies._session_factory = self.Session

        self.app = create_app(Settings(
            app_name="Auth Test API", api_prefix="/api/v1",
            jwt_secret=SECRET))

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        self.engine.dispose()

    def test_login_success(self):
        response = asgi_request(
            self.app, "POST", "/api/v1/auth/login",
            json_body={
                "email": "student@example.com",
                "password": "password123",
            })
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("access_token", data)
        self.assertEqual(data["token_type"], "bearer")
        self.assertEqual(data["expires_in"], 60 * 60)
        self.assertEqual(data["user"]["email"], "student@example.com")
        self.assertEqual(data["user"]["id"], self.user_id)
        self.assertNotIn("password_hash", data["user"])

        me = asgi_request(
            self.app, "GET", "/api/v1/auth/me",
            headers={"Authorization": "Bearer " + data["access_token"]})
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["id"], self.user_id)

    def test_login_wrong_password(self):
        response = asgi_request(
            self.app, "POST", "/api/v1/auth/login",
            json_body={
                "email": "student@example.com",
                "password": "wrong",
            })
        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.json()["error"]["code"], "unauthorized")
        self.assertEqual(
            response.json()["error"]["message"],
            "Invalid email or password.")

    def test_login_unknown_email_same_message(self):
        response = asgi_request(
            self.app, "POST", "/api/v1/auth/login",
            json_body={
                "email": "nobody@example.com",
                "password": "password123",
            })
        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.json()["error"]["message"],
            "Invalid email or password.")

    def test_login_inactive_user_fails(self):
        response = asgi_request(
            self.app, "POST", "/api/v1/auth/login",
            json_body={
                "email": "inactive@example.com",
                "password": "password123",
            })
        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.json()["error"]["message"],
            "Invalid email or password.")

    def test_missing_jwt_secret_returns_503(self):
        app = create_app(Settings(
            app_name="Auth Test API", api_prefix="/api/v1",
            jwt_secret=""))
        response = asgi_request(
            app, "POST", "/api/v1/auth/login",
            json_body={
                "email": "student@example.com",
                "password": "password123",
            })
        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json()["error"]["code"],
            "authentication_not_configured")

    def test_me_missing_header(self):
        response = asgi_request(
            self.app, "GET", "/api/v1/auth/me")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.json()["error"]["message"],
            "Missing authorization header.")

    def test_me_malformed_header(self):
        for header in ("Token abc", "Bearer", "Bearer a b"):
            response = asgi_request(
                self.app, "GET", "/api/v1/auth/me",
                headers={"Authorization": header})
            self.assertEqual(response.status_code, 401)

    def test_me_invalid_token(self):
        response = asgi_request(
            self.app, "GET", "/api/v1/auth/me",
            headers={"Authorization": "Bearer not.a.token"})
        self.assertEqual(response.status_code, 401)

    def test_me_expired_token(self):
        past = datetime.now(timezone.utc) - timedelta(hours=1)
        token = pyjwt.encode(
            {
                "sub": self.user_id,
                "iat": int(past.timestamp()),
                "exp": int(past.timestamp()),
            },
            SECRET,
            algorithm="HS256",
        )
        response = asgi_request(
            self.app, "GET", "/api/v1/auth/me",
            headers={"Authorization": "Bearer " + token})
        self.assertEqual(response.status_code, 401)

    def test_me_unknown_user(self):
        token = create_access_token(
            subject=str(uuid.uuid4()), secret=SECRET)
        response = asgi_request(
            self.app, "GET", "/api/v1/auth/me",
            headers={"Authorization": "Bearer " + token})
        self.assertEqual(response.status_code, 401)

    def test_me_inactive_user(self):
        token = create_access_token(
            subject=self.inactive_id, secret=SECRET)
        response = asgi_request(
            self.app, "GET", "/api/v1/auth/me",
            headers={"Authorization": "Bearer " + token})
        self.assertEqual(response.status_code, 401)

    def test_role_read_from_database(self):
        session = self.Session()
        auth_session = AuthSession(
            user_id=self.user_id,
            expires_at=datetime.now(timezone.utc)
            + timedelta(minutes=60))
        session.add(auth_session)
        session.commit()
        session_id = auth_session.id
        session.close()
        token = create_access_token(
            subject=self.user_id, secret=SECRET, jti=session_id)
        # Change role in DB after token issuance.
        session = self.Session()
        user = session.get(User, self.user_id)
        user.role = "supervisor"
        session.commit()
        session.close()

        response = asgi_request(
            self.app, "GET", "/api/v1/auth/me",
            headers={"Authorization": "Bearer " + token})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["role"], "supervisor")

    def test_password_hash_absent_from_me(self):
        session = self.Session()
        auth_session = AuthSession(
            user_id=self.user_id,
            expires_at=datetime.now(timezone.utc)
            + timedelta(minutes=60))
        session.add(auth_session)
        session.commit()
        session_id = auth_session.id
        session.close()
        token = create_access_token(
            subject=self.user_id, secret=SECRET, jti=session_id)
        response = asgi_request(
            self.app, "GET", "/api/v1/auth/me",
            headers={"Authorization": "Bearer " + token})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("password_hash", response.json())

    def test_app_factory_isolation_secret(self):
        # An app with a different secret cannot validate tokens
        # signed by SECRET, and login uses its own (empty) secret.
        app = create_app(Settings(
            app_name="Other", api_prefix="/api/v1", jwt_secret=""))
        response = asgi_request(
            app, "POST", "/api/v1/auth/login",
            json_body={
                "email": "student@example.com",
                "password": "password123",
            })
        self.assertEqual(response.status_code, 503)


if __name__ == "__main__":
    unittest.main()


class LoginRateLimitTests(unittest.TestCase):

    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False)
        self.session = self.Session()
        self.user_id = str(uuid.uuid4())
        self.session.add(User(
            id=self.user_id, email="student@example.com",
            full_name="Student", password_hash=hash_password("password123"),
            role="student", status="active"))
        self.session.commit()
        self.session.close()

        self._orig_engine = dependencies._engine
        self._orig_factory = dependencies._session_factory
        dependencies._engine = None
        dependencies._session_factory = self.Session

        self.app = create_app(Settings(
            app_name="Rate Limit Test API", api_prefix="/api/v1",
            jwt_secret=SECRET,
            login_rate_limit_window_seconds=60,
            login_rate_limit_max_attempts_per_ip=100,
            login_rate_limit_max_attempts_per_account=2))

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        self.engine.dispose()

    def _login(self, email, password):
        return asgi_request(
            self.app, "POST", "/api/v1/auth/login",
            json_body={"email": email, "password": password})

    def test_repeated_failures_are_rate_limited(self):
        self.assertEqual(
            self._login("student@example.com", "wrong").status_code, 401)
        self.assertEqual(
            self._login("student@example.com", "wrong").status_code, 401)
        response = self._login("student@example.com", "wrong")
        self.assertEqual(response.status_code, 429)
        self.assertIn("retry-after", response.headers)

    def test_unknown_email_is_rate_limited(self):
        self.assertEqual(
            self._login("nobody@example.com", "wrong").status_code, 401)
        self.assertEqual(
            self._login("nobody@example.com", "wrong").status_code, 401)
        self.assertEqual(
            self._login("nobody@example.com", "wrong").status_code, 429)

    def test_successful_login_resets_account_counter(self):
        self.assertEqual(
            self._login("student@example.com", "wrong").status_code, 401)
        self.assertEqual(
            self._login("student@example.com", "password123").status_code, 200)
        # Counter was reset, so one more failure is allowed.
        self.assertEqual(
            self._login("student@example.com", "wrong").status_code, 401)

    def test_different_accounts_have_separate_limits(self):
        self.session = self.Session()
        self.session.add(User(
            id=str(uuid.uuid4()), email="other@example.com",
            full_name="Other", password_hash=hash_password("password123"),
            role="student", status="active"))
        self.session.commit()
        self.session.close()

        self.assertEqual(
            self._login("student@example.com", "wrong").status_code, 401)
        self.assertEqual(
            self._login("student@example.com", "wrong").status_code, 401)
        self.assertEqual(
            self._login("student@example.com", "wrong").status_code, 429)

        # Other account is not blocked.
        self.assertEqual(
            self._login("other@example.com", "wrong").status_code, 401)


class LoginRateLimitStorageFailureTests(unittest.TestCase):

    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False)
        self.session = self.Session()
        self.user_id = str(uuid.uuid4())
        self.session.add(User(
            id=self.user_id, email="student@example.com",
            full_name="Student", password_hash=hash_password("password123"),
            role="student", status="active"))
        self.session.commit()
        self.session.close()

        self._orig_engine = dependencies._engine
        self._orig_factory = dependencies._session_factory
        dependencies._engine = None
        dependencies._session_factory = self.Session

        self.app = create_app(Settings(
            app_name="Rate Limit Failure Test API", api_prefix="/api/v1",
            jwt_secret=SECRET,
            login_rate_limit_window_seconds=60,
            login_rate_limit_max_attempts_per_ip=100,
            login_rate_limit_max_attempts_per_account=2))

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        self.engine.dispose()

    def _login(self, email, password):
        return asgi_request(
            self.app, "POST", "/api/v1/auth/login",
            json_body={"email": email, "password": password})

    def test_rate_limit_read_failure_returns_503(self):
        with patch("api.routers.auth._count_attempts", side_effect=RuntimeError("db down")):
            response = self._login("student@example.com", "password123")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json()["error"]["code"],
            "authentication_unavailable")

    def test_rate_limit_storage_recovery_allows_login(self):
        with patch("api.routers.auth._count_attempts", side_effect=RuntimeError("db down")):
            self.assertEqual(
                self._login("student@example.com", "password123").status_code, 503)
        # Storage available again.
        response = self._login("student@example.com", "password123")
        self.assertEqual(response.status_code, 200)
