"""Phase 8.2: authentication session revocation tests."""

import threading
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, event as sa_event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.dependencies as dependencies
from api.config import Settings
from api.main import create_app
from api.models import AuthSession, Base, User
from api.security import (
    create_access_token,
    hash_password,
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


class AuthSessionRevocationTests(unittest.TestCase):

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
            app_name="Session Test API", api_prefix="/api/v1",
            jwt_secret=SECRET))

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        self.engine.dispose()

    def _login(self):
        response = asgi_request(
            self.app, "POST", "/api/v1/auth/login",
            json_body={
                "email": "student@example.com",
                "password": "password123",
            })
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_login_success_creates_session(self):
        data = self._login()
        me = asgi_request(
            self.app, "GET", "/api/v1/auth/me",
            headers={"Authorization": "Bearer " + data["access_token"]})
        self.assertEqual(me.status_code, 200)

    def test_valid_access_token(self):
        data = self._login()
        me = asgi_request(
            self.app, "GET", "/api/v1/auth/me",
            headers={"Authorization": "Bearer " + data["access_token"]})
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["id"], self.user_id)

    def test_expired_access_token(self):
        import jwt as pyjwt
        past = datetime.now(timezone.utc) - timedelta(hours=1)
        token = pyjwt.encode(
            {"sub": self.user_id, "iat": int(past.timestamp()),
             "exp": int(past.timestamp())},
            SECRET, algorithm="HS256")
        response = asgi_request(
            self.app, "GET", "/api/v1/auth/me",
            headers={"Authorization": "Bearer " + token})
        self.assertEqual(response.status_code, 401)

    def test_logout_revokes_token(self):
        data = self._login()
        token = data["access_token"]
        logout = asgi_request(
            self.app, "POST", "/api/v1/auth/logout",
            headers={"Authorization": "Bearer " + token})
        self.assertEqual(logout.status_code, 204)
        me = asgi_request(
            self.app, "GET", "/api/v1/auth/me",
            headers={"Authorization": "Bearer " + token})
        self.assertEqual(me.status_code, 401)

    def test_reuse_revoked_token(self):
        data = self._login()
        token = data["access_token"]
        asgi_request(
            self.app, "POST", "/api/v1/auth/logout",
            headers={"Authorization": "Bearer " + token})
        for _ in range(2):
            me = asgi_request(
                self.app, "GET", "/api/v1/auth/me",
                headers={"Authorization": "Bearer " + token})
            self.assertEqual(me.status_code, 401)

    def test_disabled_account(self):
        data = self._login()
        token = data["access_token"]
        session = self.Session()
        user = session.get(User, self.user_id)
        user.status = "disabled"
        session.commit()
        session.close()
        me = asgi_request(
            self.app, "GET", "/api/v1/auth/me",
            headers={"Authorization": "Bearer " + token})
        self.assertEqual(me.status_code, 401)

    def test_session_expiration(self):
        session = self.Session()
        auth_session = AuthSession(
            user_id=self.user_id,
            expires_at=datetime.now(timezone.utc) - timedelta(minutes=1))
        session.add(auth_session)
        session.commit()
        session_id = auth_session.id
        session.close()
        token = create_access_token(
            subject=self.user_id, secret=SECRET, jti=session_id,
            expires_minutes=60)
        me = asgi_request(
            self.app, "GET", "/api/v1/auth/me",
            headers={"Authorization": "Bearer " + token})
        self.assertEqual(me.status_code, 401)

    def test_multiple_sessions(self):
        first = self._login()
        second = self._login()
        first_token = first["access_token"]
        second_token = second["access_token"]
        # Revoke the first session via logout.
        asgi_request(
            self.app, "POST", "/api/v1/auth/logout",
            headers={"Authorization": "Bearer " + first_token})
        self.assertEqual(asgi_request(
            self.app, "GET", "/api/v1/auth/me",
            headers={"Authorization": "Bearer " + first_token}
        ).status_code, 401)
        self.assertEqual(asgi_request(
            self.app, "GET", "/api/v1/auth/me",
            headers={"Authorization": "Bearer " + second_token}
        ).status_code, 200)

    def test_concurrent_logout(self):
        data = self._login()
        token = data["access_token"]
        results = []
        start_barrier = threading.Barrier(2)

        def call():
            start_barrier.wait()
            results.append(asgi_request(
                self.app, "POST", "/api/v1/auth/logout",
                headers={"Authorization": "Bearer " + token}))

        threads = [threading.Thread(target=call) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5)
        self.assertEqual(len(results), 2)
        for r in results:
            self.assertEqual(r.status_code, 204)
        me = asgi_request(
            self.app, "GET", "/api/v1/auth/me",
            headers={"Authorization": "Bearer " + token})
        self.assertEqual(me.status_code, 401)

    def test_revoke_specific_session(self):
        first = self._login()
        # Create a second session directly to revoke by id.
        session = self.Session()
        auth_session = AuthSession(
            user_id=self.user_id,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=60))
        session.add(auth_session)
        session.commit()
        session_id = auth_session.id
        session.close()
        token = create_access_token(
            subject=self.user_id, secret=SECRET, jti=session_id,
            expires_minutes=60)
        # Revoke by id using the first token's auth.
        revoke = asgi_request(
            self.app, "DELETE",
            f"/api/v1/auth/sessions/{session_id}",
            headers={"Authorization": "Bearer " + first["access_token"]})
        self.assertEqual(revoke.status_code, 204)
        me = asgi_request(
            self.app, "GET", "/api/v1/auth/me",
            headers={"Authorization": "Bearer " + token})
        self.assertEqual(me.status_code, 401)

    def test_sessions_list(self):
        self._login()
        data = self._login()
        response = asgi_request(
            self.app, "GET", "/api/v1/auth/sessions",
            headers={"Authorization": "Bearer " + data["access_token"]})
        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(len(response.json()), 2)


if __name__ == "__main__":
    unittest.main()
