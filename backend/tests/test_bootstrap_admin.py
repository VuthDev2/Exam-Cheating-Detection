"""Stage 8.5-B: initial administrator bootstrap tests."""

import threading
import unittest
import uuid
from unittest.mock import patch

from sqlalchemy import create_engine, event as sa_event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.dependencies as dependencies
from api.models import Base, User
from api.security import hash_password
from bootstrap_admin import (
    BootstrapError,
    bootstrap_administrator,
    main,
)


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


class BootstrapAdminTests(unittest.TestCase):

    def setUp(self):
        self.engine = make_engine()
        self.Session = sessionmaker(
            bind=self.engine, expire_on_commit=False
        )
        self._orig_engine = dependencies._engine
        self._orig_factory = dependencies._session_factory
        dependencies._engine = None
        dependencies._session_factory = self.Session

    def tearDown(self):
        dependencies._engine = self._orig_engine
        dependencies._session_factory = self._orig_factory
        self.engine.dispose()

    def _active_admins(self):
        session = self.Session()
        try:
            return session.query(User).filter(
                User.role == "administrator",
                User.status == "active",
            ).count()
        finally:
            session.close()

    def test_bootstrap_creates_first_administrator(self):
        user = bootstrap_administrator(
            self.Session,
            email="first-admin@example.com",
            full_name="First Admin",
            password="password123",
        )
        self.assertEqual(user.role, "administrator")
        self.assertEqual(user.status, "active")
        self.assertEqual(self._active_admins(), 1)

        session = self.Session()
        try:
            stored = session.get(User, user.id)
            from api.security import verify_password

            self.assertTrue(
                verify_password("password123", stored.password_hash)
            )
        finally:
            session.close()

    def test_bootstrap_refuses_existing_active_admin(self):
        bootstrap_administrator(
            self.Session,
            email="first-admin@example.com",
            full_name="First Admin",
            password="password123",
        )
        with self.assertRaises(BootstrapError):
            bootstrap_administrator(
                self.Session,
                email="second-admin@example.com",
                full_name="Second Admin",
                password="password123",
            )
        self.assertEqual(self._active_admins(), 1)

    def test_bootstrap_validates_inputs(self):
        for kwargs in (
            {"email": "", "full_name": "Name", "password": "password123"},
            {"email": "a@example.com", "full_name": "", "password": "password123"},
            {"email": "a@example.com", "full_name": "Name", "password": ""},
        ):
            with self.assertRaises(ValueError):
                bootstrap_administrator(self.Session, **kwargs)

    def test_concurrent_bootstrap_creates_one_admin(self):
        results = []
        errors = []

        def worker():
            try:
                user = bootstrap_administrator(
                    self.Session,
                    email=f"admin-{uuid.uuid4()}@example.com",
                    full_name="Concurrent Admin",
                    password="password123",
                )
                results.append(user)
            except BootstrapError as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(len(results), 1)
        self.assertEqual(len(errors), 7)
        self.assertEqual(self._active_admins(), 1)

    def test_database_failure_leaves_no_admin(self):
        from api.services import user_service as user_service_module

        original_create = user_service_module.UserService.create_user

        def failing_create(self, session, **kwargs):
            raise RuntimeError("database write failed")

        user_service_module.UserService.create_user = failing_create
        try:
            with self.assertRaises(RuntimeError):
                bootstrap_administrator(
                    self.Session,
                    email="failed@example.com",
                    full_name="Failed Admin",
                    password="password123",
                )
        finally:
            user_service_module.UserService.create_user = original_create

        self.assertEqual(self._active_admins(), 0)

    def test_bootstrap_does_not_print_password(self):
        import io
        import contextlib

        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            with patch(
                "bootstrap_admin.get_session_factory",
                return_value=self.Session,
            ), patch(
                "bootstrap_admin.shutdown_database",
            ), patch(
                "builtins.input",
                side_effect=["secure@example.com", "Secure Admin"],
            ), patch(
                "getpass.getpass",
                side_effect=["secret-password", "secret-password"],
            ):
                exit_code = main([])
        self.assertEqual(exit_code, 0)
        output = captured.getvalue()
        self.assertIn("Created administrator: secure@example.com", output)
        self.assertNotIn("secret-password", output)


if __name__ == "__main__":
    unittest.main()
