"""Retention dry-run evaluation API tests."""

import unittest
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, event as sa_event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.dependencies as dependencies
from api.config import Settings
from api.main import create_app
from api.models import Base, User
from api.security import create_access_token, hash_password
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


class RetentionEvaluationApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False
        )
        self.session = self.Session()

        self.admin_id = str(uuid.uuid4())
        self.session.add(
            User(
                id=self.admin_id,
                email="admin@example.com",
                full_name="Admin",
                password_hash=hash_password("password123"),
                role="administrator",
                status="active",
            )
        )
        self.session.commit()
        self.session.close()

        self._orig_engine = dependencies._engine
        self._orig_factory = dependencies._session_factory
        dependencies._engine = None
        dependencies._session_factory = self.Session

        self.app = create_app(
            Settings(
                app_name="Retention Eval Test",
                api_prefix="/api/v1",
                jwt_secret=SECRET,
            )
        )
        self.admin_token = create_access_token(
            subject=self.admin_id, secret=SECRET
        )

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        self.engine.dispose()

    def auth(self, token):
        return {"Authorization": "Bearer " + token}

    def create_policy(self, category, days, version="v1",
                      active=True, approve=True, effective=None):
        resp = asgi_request(
            self.app, "POST", "/api/v1/retention-policies",
            headers=self.auth(self.admin_token),
            json_body={
                "record_category": category,
                "retention_duration_days": days,
                "policy_version": version,
            },
        )
        pid = resp.json()["id"]
        if approve:
            asgi_request(
                self.app, "POST",
                f"/api/v1/retention-policies/{pid}/approve",
                headers=self.auth(self.admin_token),
                json_body={
                    "effective_date": effective,
                } if effective else {},
            )
        if active and approve:
            asgi_request(
                self.app, "POST",
                f"/api/v1/retention-policies/{pid}/activate",
                headers=self.auth(self.admin_token),
            )
        return pid

    def test_draft_policy_excluded(self):
        self.create_policy("login_attempts", 1, active=False,
                           approve=False)
        resp = asgi_request(
            self.app, "POST", "/api/v1/retention-policies/evaluate",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), [])

    def test_inactive_policy_excluded(self):
        self.create_policy("login_attempts", 1, active=False)
        resp = asgi_request(
            self.app, "POST", "/api/v1/retention-policies/evaluate",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(resp.json(), [])

    def test_null_duration_blocks(self):
        self.create_policy("login_attempts", None, approve=False)
        # cannot approve without duration; evaluation list empty
        resp = asgi_request(
            self.app, "POST", "/api/v1/retention-policies/evaluate",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(resp.json(), [])

    def test_future_effective_excluded(self):
        future = (
            datetime.now(timezone.utc) + timedelta(days=5)
        ).isoformat()
        self.create_policy("login_attempts", 1, effective=future)
        resp = asgi_request(
            self.app, "POST", "/api/v1/retention-policies/evaluate",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(resp.json(), [])

    def test_expired_records_candidate(self):
        from api.models.login_attempt import LoginAttempt
        old = datetime.now(timezone.utc) - timedelta(days=10)
        row = LoginAttempt(id=str(uuid.uuid4()), key="k",
                           created_at=old)
        s = self.Session()
        s.add(row)
        s.commit()
        s.close()

        self.create_policy("login_attempts", 1)
        resp = asgi_request(
            self.app, "POST", "/api/v1/retention-policies/evaluate",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["candidate_count"], 1)

    def test_recent_records_excluded(self):
        from api.models.login_attempt import LoginAttempt
        recent = datetime.now(timezone.utc)
        row = LoginAttempt(id=str(uuid.uuid4()), key="k",
                           created_at=recent)
        s = self.Session()
        s.add(row)
        s.commit()
        s.close()

        self.create_policy("login_attempts", 30)
        resp = asgi_request(
            self.app, "POST", "/api/v1/retention-policies/evaluate",
            headers=self.auth(self.admin_token),
        )
        data = resp.json()
        self.assertEqual(data[0]["candidate_count"], 0)

    def test_evaluation_read_only(self):
        from api.models.login_attempt import LoginAttempt
        old = datetime.now(timezone.utc) - timedelta(days=10)
        row = LoginAttempt(id=str(uuid.uuid4()), key="k",
                           created_at=old)
        s = self.Session()
        s.add(row)
        s.commit()
        s.close()

        before = self.Session().query(LoginAttempt).count()
        self.create_policy("login_attempts", 1)
        asgi_request(
            self.app, "POST", "/api/v1/retention-policies/evaluate",
            headers=self.auth(self.admin_token),
        )
        after = self.Session().query(LoginAttempt).count()
        self.assertEqual(before, after)

    def test_unsupported_category_blocked(self):
        self.create_policy("unknown_category", 1)
        # policy active/approved; evaluation returns report with unsupported
        resp = asgi_request(
            self.app, "POST", "/api/v1/retention-policies/evaluate",
            headers=self.auth(self.admin_token),
        )
        data = resp.json()
        self.assertEqual(len(data), 1)
        self.assertTrue(data[0]["unsupported"])
        self.assertEqual(data[0]["candidate_count"], 0)

    def test_student_denied(self):
        # create student
        sid = str(uuid.uuid4())
        s = self.Session()
        s.add(User(id=sid, email="st@example.com",
                   full_name="St", password_hash=hash_password("password123"),
                   role="student", status="active"))
        s.commit()
        s.close()
        token = create_access_token(subject=sid, secret=SECRET)
        resp = asgi_request(
            self.app, "POST", "/api/v1/retention-policies/evaluate",
            headers=self.auth(token),
        )
        self.assertEqual(resp.status_code, 403)
