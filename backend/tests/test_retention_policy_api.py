"""Retention policy configuration API tests."""

import unittest
import uuid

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


class RetentionPolicyApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False
        )
        self.session = self.Session()

        self.admin_id = str(uuid.uuid4())
        self.student_id = str(uuid.uuid4())
        self.supervisor_id = str(uuid.uuid4())
        self.session.add_all(
            [
                User(
                    id=self.admin_id,
                    email="admin@example.com",
                    full_name="Admin",
                    password_hash=hash_password("password123"),
                    role="administrator",
                    status="active",
                ),
                User(
                    id=self.student_id,
                    email="student@example.com",
                    full_name="Student",
                    password_hash=hash_password("password123"),
                    role="student",
                    status="active",
                ),
                User(
                    id=self.supervisor_id,
                    email="supervisor@example.com",
                    full_name="Supervisor",
                    password_hash=hash_password("password123"),
                    role="supervisor",
                    status="active",
                ),
            ]
        )
        self.session.commit()
        self.session.close()

        self._orig_engine = dependencies._engine
        self._orig_factory = dependencies._session_factory
        dependencies._engine = None
        dependencies._session_factory = self.Session

        self.app = create_app(
            Settings(
                app_name="Retention Policy Test",
                api_prefix="/api/v1",
                jwt_secret=SECRET,
            )
        )
        self.admin_token = create_access_token(
            subject=self.admin_id, secret=SECRET
        )
        self.student_token = create_access_token(
            subject=self.student_id, secret=SECRET
        )
        self.supervisor_token = create_access_token(
            subject=self.supervisor_id, secret=SECRET
        )

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        self.engine.dispose()

    def auth(self, token):
        return {"Authorization": "Bearer " + token}

    def test_student_cannot_list_policies(self):
        response = asgi_request(
            self.app, "GET", "/api/v1/retention-policies",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_create_policy_with_unset_duration(self):
        response = asgi_request(
            self.app, "POST", "/api/v1/retention-policies",
            headers=self.auth(self.admin_token),
            json_body={
                "record_category": "operational_monitoring",
                "retention_duration_days": None,
                "policy_version": "v1",
                "legal_hold_supported": True,
            },
        )
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertIsNone(data["retention_duration_days"])
        self.assertEqual(data["approval_status"], "draft")
        self.assertFalse(data["active"])

    def test_cannot_approve_without_duration(self):
        create = asgi_request(
            self.app, "POST", "/api/v1/retention-policies",
            headers=self.auth(self.admin_token),
            json_body={
                "record_category": "operational_monitoring",
                "retention_duration_days": None,
                "policy_version": "v1",
            },
        )
        pid = create.json()["id"]
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/retention-policies/{pid}/approve",
            headers=self.auth(self.admin_token),
            json_body={"approving_authority": "admin"},
        )
        self.assertEqual(response.status_code, 422)

    def test_approve_and_activate(self):
        create = asgi_request(
            self.app, "POST", "/api/v1/retention-policies",
            headers=self.auth(self.admin_token),
            json_body={
                "record_category": "operational_monitoring",
                "retention_duration_days": 30,
                "policy_version": "v1",
            },
        )
        pid = create.json()["id"]
        approve = asgi_request(
            self.app, "POST",
            f"/api/v1/retention-policies/{pid}/approve",
            headers=self.auth(self.admin_token),
            json_body={"approving_authority": "admin"},
        )
        self.assertEqual(approve.status_code, 200)
        self.assertEqual(approve.json()["approval_status"], "approved")

        activate = asgi_request(
            self.app, "POST",
            f"/api/v1/retention-policies/{pid}/activate",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(activate.status_code, 200)
        self.assertTrue(activate.json()["active"])

    def test_cannot_activate_draft(self):
        create = asgi_request(
            self.app, "POST", "/api/v1/retention-policies",
            headers=self.auth(self.admin_token),
            json_body={
                "record_category": "operational_monitoring",
                "retention_duration_days": 30,
                "policy_version": "v1",
            },
        )
        pid = create.json()["id"]
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/retention-policies/{pid}/activate",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 409)

    def test_cannot_modify_active_policy(self):
        create = asgi_request(
            self.app, "POST", "/api/v1/retention-policies",
            headers=self.auth(self.admin_token),
            json_body={
                "record_category": "operational_monitoring",
                "retention_duration_days": 30,
                "policy_version": "v1",
            },
        )
        pid = create.json()["id"]
        asgi_request(
            self.app, "POST",
            f"/api/v1/retention-policies/{pid}/approve",
            headers=self.auth(self.admin_token),
            json_body={"approving_authority": "admin"},
        )
        asgi_request(
            self.app, "POST",
            f"/api/v1/retention-policies/{pid}/activate",
            headers=self.auth(self.admin_token),
        )
        response = asgi_request(
            self.app, "PATCH",
            f"/api/v1/retention-policies/{pid}",
            headers=self.auth(self.admin_token),
            json_body={"policy_version": "v2"},
        )
        self.assertEqual(response.status_code, 409)

    def test_revoke_requires_deactivation(self):
        create = asgi_request(
            self.app, "POST", "/api/v1/retention-policies",
            headers=self.auth(self.admin_token),
            json_body={
                "record_category": "operational_monitoring",
                "retention_duration_days": 30,
                "policy_version": "v1",
            },
        )
        pid = create.json()["id"]
        asgi_request(
            self.app, "POST",
            f"/api/v1/retention-policies/{pid}/approve",
            headers=self.auth(self.admin_token),
            json_body={"approving_authority": "admin"},
        )
        asgi_request(
            self.app, "POST",
            f"/api/v1/retention-policies/{pid}/activate",
            headers=self.auth(self.admin_token),
        )
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/retention-policies/{pid}/revoke",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 409)

    def test_unset_duration_via_update(self):
        create = asgi_request(
            self.app, "POST", "/api/v1/retention-policies",
            headers=self.auth(self.admin_token),
            json_body={
                "record_category": "operational_monitoring",
                "retention_duration_days": 30,
                "policy_version": "v1",
            },
        )
        pid = create.json()["id"]
        response = asgi_request(
            self.app, "PATCH",
            f"/api/v1/retention-policies/{pid}",
            headers=self.auth(self.admin_token),
            json_body={"retention_duration_days": None},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["retention_duration_days"])

    def test_duplicate_category_version_rejected(self):
        asgi_request(
            self.app, "POST", "/api/v1/retention-policies",
            headers=self.auth(self.admin_token),
            json_body={
                "record_category": "operational_monitoring",
                "retention_duration_days": 30,
                "policy_version": "v1",
            },
        )
        response = asgi_request(
            self.app, "POST", "/api/v1/retention-policies",
            headers=self.auth(self.admin_token),
            json_body={
                "record_category": "operational_monitoring",
                "retention_duration_days": 60,
                "policy_version": "v1",
            },
        )
        self.assertEqual(response.status_code, 409)

    def test_cannot_reapprove_approved_policy(self):
        create = asgi_request(
            self.app, "POST", "/api/v1/retention-policies",
            headers=self.auth(self.admin_token),
            json_body={
                "record_category": "operational_monitoring",
                "retention_duration_days": 30,
                "policy_version": "v1",
            },
        )
        pid = create.json()["id"]
        asgi_request(
            self.app, "POST",
            f"/api/v1/retention-policies/{pid}/approve",
            headers=self.auth(self.admin_token),
            json_body={"approving_authority": "attacker"},
        )
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/retention-policies/{pid}/approve",
            headers=self.auth(self.admin_token),
            json_body={"approving_authority": "attacker"},
        )
        self.assertEqual(response.status_code, 409)

    def test_approval_authority_derived_from_admin(self):
        create = asgi_request(
            self.app, "POST", "/api/v1/retention-policies",
            headers=self.auth(self.admin_token),
            json_body={
                "record_category": "operational_monitoring",
                "retention_duration_days": 30,
                "policy_version": "v1",
            },
        )
        pid = create.json()["id"]
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/retention-policies/{pid}/approve",
            headers=self.auth(self.admin_token),
            json_body={"approving_authority": "attacker"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(
            response.json()["approving_authority"], "attacker"
        )

    def test_revoked_policy_cannot_be_reactivated(self):
        create = asgi_request(
            self.app, "POST", "/api/v1/retention-policies",
            headers=self.auth(self.admin_token),
            json_body={
                "record_category": "operational_monitoring",
                "retention_duration_days": 30,
                "policy_version": "v1",
            },
        )
        pid = create.json()["id"]
        asgi_request(
            self.app, "POST",
            f"/api/v1/retention-policies/{pid}/approve",
            headers=self.auth(self.admin_token),
            json_body={},
        )
        asgi_request(
            self.app, "POST",
            f"/api/v1/retention-policies/{pid}/deactivate",
            headers=self.auth(self.admin_token),
        )
        asgi_request(
            self.app, "POST",
            f"/api/v1/retention-policies/{pid}/revoke",
            headers=self.auth(self.admin_token),
        )
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/retention-policies/{pid}/activate",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 409)

    def test_future_effective_date_blocks_activation(self):
        from datetime import datetime, timedelta, timezone
        future = (
            datetime.now(timezone.utc) + timedelta(days=5)
        ).isoformat()
        create = asgi_request(
            self.app, "POST", "/api/v1/retention-policies",
            headers=self.auth(self.admin_token),
            json_body={
                "record_category": "operational_monitoring",
                "retention_duration_days": 30,
                "policy_version": "v1",
            },
        )
        pid = create.json()["id"]
        asgi_request(
            self.app, "POST",
            f"/api/v1/retention-policies/{pid}/approve",
            headers=self.auth(self.admin_token),
            json_body={"effective_date": future},
        )
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/retention-policies/{pid}/activate",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 409)

    def test_unauthenticated_denied(self):
        response = asgi_request(
            self.app, "GET", "/api/v1/retention-policies",
        )
        self.assertIn(response.status_code, (401, 403))

    def test_supervisor_denied(self):
        response = asgi_request(
            self.app, "GET", "/api/v1/retention-policies",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_concurrent_activation_leaves_one_active(self):
        import threading
        ids = []
        for _ in range(2):
            create = asgi_request(
                self.app, "POST", "/api/v1/retention-policies",
                headers=self.auth(self.admin_token),
                json_body={
                    "record_category": "concurrent_cat",
                    "retention_duration_days": 30,
                    "policy_version": f"v{len(ids)}",
                },
            )
            pid = create.json()["id"]
            asgi_request(
                self.app, "POST",
                f"/api/v1/retention-policies/{pid}/approve",
                headers=self.auth(self.admin_token),
                json_body={},
            )
            ids.append(pid)

        errors = []

        def worker(pid):
            try:
                asgi_request(
                    self.app, "POST",
                    f"/api/v1/retention-policies/{pid}/activate",
                    headers=self.auth(self.admin_token),
                )
            except Exception as exc:  # pragma: no cover
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(p,)) for p in ids]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        # count active in category via list
        response = asgi_request(
            self.app, "GET", "/api/v1/retention-policies",
            headers=self.auth(self.admin_token),
        )
        active = [
            p for p in response.json()
            if p["record_category"] == "concurrent_cat"
            and p["active"]
        ]
        self.assertEqual(len(active), 1)
