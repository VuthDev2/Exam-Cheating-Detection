"""Stage 8.4-E: user administration API tests."""

import unittest
import uuid

from sqlalchemy import create_engine, event as sa_event, select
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


class UserAdminTests(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False
        )
        self.session = self.Session()

        self.admin_id = str(uuid.uuid4())
        self.supervisor_id = str(uuid.uuid4())
        self.student_id = str(uuid.uuid4())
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
                    id=self.supervisor_id,
                    email="supervisor@example.com",
                    full_name="Supervisor",
                    password_hash=hash_password("password123"),
                    role="supervisor",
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
                app_name="User Admin Test API",
                api_prefix="/api/v1",
                jwt_secret=SECRET,
            )
        )
        self.admin_token = create_access_token(
            subject=self.admin_id, secret=SECRET
        )
        self.supervisor_token = create_access_token(
            subject=self.supervisor_id, secret=SECRET
        )
        self.student_token = create_access_token(
            subject=self.student_id, secret=SECRET
        )

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        self.engine.dispose()

    def auth(self, token):
        return {"Authorization": "Bearer " + token}

    def test_unauthenticated_list_rejected(self):
        response = asgi_request(self.app, "GET", "/api/v1/users")
        self.assertEqual(response.status_code, 401)

    def test_supervisor_list_rejected(self):
        response = asgi_request(
            self.app, "GET", "/api/v1/users",
            headers=self.auth(self.supervisor_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_student_list_rejected(self):
        response = asgi_request(
            self.app, "GET", "/api/v1/users",
            headers=self.auth(self.student_token),
        )
        self.assertEqual(response.status_code, 403)

    def test_admin_list(self):
        response = asgi_request(
            self.app, "GET", "/api/v1/users",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 3)

    def test_list_pagination_and_filter(self):
        for index in range(5):
            self.session = self.Session()
            self.session.add(
                User(
                    email=f"extra{index}@example.com",
                    full_name=f"Extra {index}",
                    password_hash=hash_password("password123"),
                    role="student",
                    status="active",
                )
            )
            self.session.commit()
            self.session.close()

        response = asgi_request(
            self.app, "GET",
            "/api/v1/users?role=student&limit=2&offset=1",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 2)
        for item in response.json():
            self.assertEqual(item["role"], "student")
            self.assertNotIn("password_hash", item)

    def test_create_user(self):
        response = asgi_request(
            self.app, "POST", "/api/v1/users",
            headers=self.auth(self.admin_token),
            json_body={
                "email": "new@example.com",
                "full_name": "New User",
                "password": "password123",
                "role": "student",
            },
        )
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["email"], "new@example.com")
        self.assertNotIn("password_hash", data)

        session = self.Session()
        user = session.scalars(
            select(User).where(User.email == "new@example.com")
        ).first()
        self.assertIsNotNone(user)
        from api.security import verify_password

        self.assertTrue(
            verify_password("password123", user.password_hash)
        )
        session.close()

    def test_create_duplicate_email(self):
        response = asgi_request(
            self.app, "POST", "/api/v1/users",
            headers=self.auth(self.admin_token),
            json_body={
                "email": "student@example.com",
                "full_name": "Duplicate",
                "password": "password123",
                "role": "student",
            },
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.json()["error"]["code"], "duplicate_email"
        )

    def test_create_invalid_email(self):
        response = asgi_request(
            self.app, "POST", "/api/v1/users",
            headers=self.auth(self.admin_token),
            json_body={
                "email": "not-an-email",
                "full_name": "Bad Email",
                "password": "password123",
                "role": "student",
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_create_unexpected_field_rejected(self):
        response = asgi_request(
            self.app, "POST", "/api/v1/users",
            headers=self.auth(self.admin_token),
            json_body={
                "email": "unexpected@example.com",
                "full_name": "Unexpected",
                "password": "password123",
                "role": "student",
                "is_admin": True,
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_get_user(self):
        response = asgi_request(
            self.app, "GET", f"/api/v1/users/{self.student_id}",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["id"], self.student_id)

    def test_get_missing_user(self):
        response = asgi_request(
            self.app, "GET", f"/api/v1/users/{uuid.uuid4()}",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 404)

    def test_update_user(self):
        response = asgi_request(
            self.app, "PATCH", f"/api/v1/users/{self.student_id}",
            headers=self.auth(self.admin_token),
            json_body={
                "full_name": "Updated Student",
                "role": "supervisor",
                "status": "disabled",
            },
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["full_name"], "Updated Student")
        self.assertEqual(data["role"], "supervisor")
        self.assertEqual(data["status"], "disabled")

    def test_update_invalid_role(self):
        response = asgi_request(
            self.app, "PATCH", f"/api/v1/users/{self.student_id}",
            headers=self.auth(self.admin_token),
            json_body={"role": "root"},
        )
        self.assertEqual(response.status_code, 422)

    def test_update_invalid_status(self):
        response = asgi_request(
            self.app, "PATCH", f"/api/v1/users/{self.student_id}",
            headers=self.auth(self.admin_token),
            json_body={"status": "banned"},
        )
        self.assertEqual(response.status_code, 422)

    def test_update_unexpected_field_rejected(self):
        response = asgi_request(
            self.app, "PATCH", f"/api/v1/users/{self.student_id}",
            headers=self.auth(self.admin_token),
            json_body={"password_hash": "x"},
        )
        self.assertEqual(response.status_code, 422)

    def test_update_password_hash_not_allowed(self):
        response = asgi_request(
            self.app, "PATCH", f"/api/v1/users/{self.student_id}",
            headers=self.auth(self.admin_token),
            json_body={"password": "newpassword"},
        )
        self.assertEqual(response.status_code, 422)

    def test_last_admin_demotion_blocked(self):
        response = asgi_request(
            self.app, "PATCH", f"/api/v1/users/{self.admin_id}",
            headers=self.auth(self.admin_token),
            json_body={"role": "student"},
        )
        self.assertEqual(response.status_code, 409)

    def test_last_admin_deactivation_blocked(self):
        response = asgi_request(
            self.app, "PATCH", f"/api/v1/users/{self.admin_id}",
            headers=self.auth(self.admin_token),
            json_body={"status": "disabled"},
        )
        self.assertEqual(response.status_code, 409)

    def test_delete_last_admin_blocked(self):
        response = asgi_request(
            self.app, "DELETE", f"/api/v1/users/{self.admin_id}",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 409)

    def test_delete_unreferenced_user(self):
        create = asgi_request(
            self.app, "POST", "/api/v1/users",
            headers=self.auth(self.admin_token),
            json_body={
                "email": "delete-me@example.com",
                "full_name": "Delete Me",
                "password": "password123",
                "role": "student",
            },
        )
        user_id = create.json()["id"]
        response = asgi_request(
            self.app, "DELETE", f"/api/v1/users/{user_id}",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 204)
        followup = asgi_request(
            self.app, "GET", f"/api/v1/users/{user_id}",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(followup.status_code, 404)

    def test_delete_referenced_user_deactivates(self):
        from api.models.exam import Exam

        session = self.Session()
        exam = Exam(
            title="Exam",
            duration_minutes=30,
            created_by=self.student_id,
        )
        session.add(exam)
        session.commit()
        session.close()

        response = asgi_request(
            self.app, "DELETE", f"/api/v1/users/{self.student_id}",
            headers=self.auth(self.admin_token),
        )
        self.assertEqual(response.status_code, 204)

        session = self.Session()
        user = session.get(User, self.student_id)
        self.assertIsNotNone(user)
        self.assertEqual(user.status, "disabled")
        session.close()

    def test_rollback_on_duplicate(self):
        # Ensure a failed create does not leave a partial row.
        before = self.Session()
        count_before = before.query(User).count()
        before.close()

        asgi_request(
            self.app, "POST", "/api/v1/users",
            headers=self.auth(self.admin_token),
            json_body={
                "email": "student@example.com",
                "full_name": "Duplicate",
                "password": "password123",
                "role": "student",
            },
        )

        after = self.Session()
        count_after = after.query(User).count()
        after.close()
        self.assertEqual(count_before, count_after)

    def test_reset_password_sets_new_password_and_revokes_sessions(self):
        from datetime import datetime, timedelta, timezone

        from api.models.auth_session import AuthSession
        from api.security import verify_password

        session = self.Session()
        session.add(
            AuthSession(
                user_id=self.student_id,
                expires_at=datetime.now(timezone.utc)
                + timedelta(hours=1),
            )
        )
        session.commit()
        session.close()

        response = asgi_request(
            self.app, "POST",
            f"/api/v1/users/{self.student_id}/password-reset",
            headers=self.auth(self.admin_token),
            json_body={"password": "new-password-456"},
        )
        self.assertEqual(response.status_code, 204)

        session = self.Session()
        user = session.get(User, self.student_id)
        self.assertFalse(verify_password("password123", user.password_hash))
        self.assertTrue(
            verify_password("new-password-456", user.password_hash)
        )
        sessions = session.query(AuthSession).filter_by(
            user_id=self.student_id
        ).all()
        self.assertTrue(sessions)
        for auth_session in sessions:
            self.assertIsNotNone(auth_session.revoked_at)

        other = session.get(User, self.admin_id)
        self.assertTrue(verify_password("password123", other.password_hash))
        session.close()

    def test_reset_password_requires_administrator(self):
        for token in (self.supervisor_token, self.student_token):
            response = asgi_request(
                self.app, "POST",
                f"/api/v1/users/{self.student_id}/password-reset",
                headers=self.auth(token),
                json_body={"password": "new-password-456"},
            )
            self.assertEqual(response.status_code, 403)

        response = asgi_request(
            self.app, "POST",
            f"/api/v1/users/{self.student_id}/password-reset",
            json_body={"password": "new-password-456"},
        )
        self.assertEqual(response.status_code, 401)

    def test_reset_password_missing_user(self):
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/users/{uuid.uuid4()}/password-reset",
            headers=self.auth(self.admin_token),
            json_body={"password": "new-password-456"},
        )
        self.assertEqual(response.status_code, 404)

    def test_reset_password_validation(self):
        response = asgi_request(
            self.app, "POST",
            f"/api/v1/users/{self.student_id}/password-reset",
            headers=self.auth(self.admin_token),
            json_body={"password": ""},
        )
        self.assertEqual(response.status_code, 422)

        response = asgi_request(
            self.app, "POST",
            f"/api/v1/users/{self.student_id}/password-reset",
            headers=self.auth(self.admin_token),
            json_body={"password": "new-password-456", "role": "administrator"},
        )
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
