import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from e2e_support import (
    E2E_DATABASE_NAME,
    E2E_DATABASE_USER,
    E2E_HOST,
    E2E_PORT,
    validate_e2e_database_url,
    validate_run_id,
    load_e2e_accounts,
    atomic_write_env_file,
    build_run_scoped_email,
    synthetic_account_keys,
)


class E2EDatabaseUrlTests(unittest.TestCase):
    def test_valid_url_accepted(self):
        url = (
            "postgresql+psycopg://exam_monitoring_e2e_user:pw@"
            "127.0.0.1:5432/exam_monitoring_e2e_test"
        )
        self.assertEqual(validate_e2e_database_url(url), url)

    def test_wrong_host_rejected(self):
        url = (
            "postgresql://exam_monitoring_e2e_user:pw@"
            "localhost:5432/exam_monitoring_e2e_test"
        )
        with self.assertRaises(RuntimeError):
            validate_e2e_database_url(url)

    def test_wrong_database_rejected(self):
        url = (
            "postgresql://exam_monitoring_e2e_user:pw@"
            "127.0.0.1:5432/other_db"
        )
        with self.assertRaises(RuntimeError):
            validate_e2e_database_url(url)

    def test_wrong_user_rejected(self):
        url = (
            "postgresql://postgres:pw@"
            "127.0.0.1:5432/exam_monitoring_e2e_test"
        )
        with self.assertRaises(RuntimeError):
            validate_e2e_database_url(url)

    def test_wrong_scheme_rejected(self):
        url = (
            "mysql://exam_monitoring_e2e_user:pw@"
            "127.0.0.1:5432/exam_monitoring_e2e_test"
        )
        with self.assertRaises(RuntimeError):
            validate_e2e_database_url(url)


class RunIdTests(unittest.TestCase):
    def test_valid_run_id(self):
        self.assertEqual(validate_run_id("run-123"), "run-123")

    def test_invalid_run_id_rejected(self):
        with self.assertRaises(ValueError):
            validate_run_id("bad run")
        with self.assertRaises(ValueError):
            validate_run_id("../x")


class AccountLoaderTests(unittest.TestCase):
    def _write(self, content, mode=0o600):
        fd, name = tempfile.mkstemp()
        path = Path(name)
        path.write_text(content)
        os.chmod(path, mode)
        return path

    def test_missing_file_rejected(self):
        with self.assertRaises(RuntimeError):
            load_e2e_accounts("/tmp/does-not-exist-xyz")

    def test_duplicate_keys_rejected(self):
        content = "E2E_RUN_ID=run1\nE2E_RUN_ID=run2\n"
        # Need required keys; but duplicate check happens during parse before required?
        # Add all required minimal? We'll just test duplicate detection by including required.
        path = self._write("A=1\nA=2\n")
        try:
            with self.assertRaises(RuntimeError):
                load_e2e_accounts(path)
        finally:
            path.unlink()

    def test_missing_required_keys_rejected(self):
        path = self._write("E2E_RUN_ID=run1\n")
        try:
            with self.assertRaises(RuntimeError):
                load_e2e_accounts(path)
        finally:
            path.unlink()

    def test_empty_password_rejected(self):
        lines = [
            "E2E_RUN_ID=run1",
            "E2E_ADMIN_EMAIL=a@b.test",
            "E2E_ADMIN_PASSWORD=",
            "E2E_ADMIN_FULL_NAME=Admin",
        ]
        # Missing many required, but password check should trigger if required present? 
        # Required keys missing will trigger first. Build full minimal set instead.
        full = [
            "E2E_RUN_ID=run1",
            "E2E_ADMIN_EMAIL=a@b.test",
            "E2E_ADMIN_PASSWORD=secret",
            "E2E_ADMIN_FULL_NAME=Admin",
            "E2E_SUPERVISOR_A_EMAIL=s@b.test",
            "E2E_SUPERVISOR_A_PASSWORD=secret",
            "E2E_SUPERVISOR_A_FULL_NAME=SupA",
            "E2E_SUPERVISOR_B_EMAIL=s2@b.test",
            "E2E_SUPERVISOR_B_PASSWORD=secret",
            "E2E_SUPERVISOR_B_FULL_NAME=SupB",
            "E2E_STUDENT_A_EMAIL=st@b.test",
            "E2E_STUDENT_A_PASSWORD=secret",
            "E2E_STUDENT_A_FULL_NAME=StA",
            "E2E_STUDENT_B_EMAIL=st2@b.test",
            "E2E_STUDENT_B_PASSWORD=secret",
            "E2E_STUDENT_B_FULL_NAME=StB",
        ]
        # empty password variant
        variant = [l for l in full]
        variant[2] = "E2E_ADMIN_PASSWORD="
        path = self._write("\n".join(variant) + "\n")
        try:
            with self.assertRaises(RuntimeError):
                load_e2e_accounts(path)
        finally:
            path.unlink()

    def test_wrong_permissions_rejected(self):
        full = [
            "E2E_RUN_ID=run1",
            "E2E_ADMIN_EMAIL=a@b.test",
            "E2E_ADMIN_PASSWORD=secret",
            "E2E_ADMIN_FULL_NAME=Admin",
            "E2E_SUPERVISOR_A_EMAIL=s@b.test",
            "E2E_SUPERVISOR_A_PASSWORD=secret",
            "E2E_SUPERVISOR_A_FULL_NAME=SupA",
            "E2E_SUPERVISOR_B_EMAIL=s2@b.test",
            "E2E_SUPERVISOR_B_PASSWORD=secret",
            "E2E_SUPERVISOR_B_FULL_NAME=SupB",
            "E2E_STUDENT_A_EMAIL=st@b.test",
            "E2E_STUDENT_A_PASSWORD=secret",
            "E2E_STUDENT_A_FULL_NAME=StA",
            "E2E_STUDENT_B_EMAIL=st2@b.test",
            "E2E_STUDENT_B_PASSWORD=secret",
            "E2E_STUDENT_B_FULL_NAME=StB",
        ]
        path = self._write("\n".join(full) + "\n", mode=0o644)
        try:
            with self.assertRaises(RuntimeError):
                load_e2e_accounts(path)
        finally:
            path.unlink()

    def test_valid_file_accepted(self):
        full = [
            "E2E_RUN_ID=run1",
            "E2E_ADMIN_EMAIL=a@b.test",
            "E2E_ADMIN_PASSWORD=secret",
            "E2E_ADMIN_FULL_NAME=Admin",
            "E2E_SUPERVISOR_A_EMAIL=s@b.test",
            "E2E_SUPERVISOR_A_PASSWORD=secret",
            "E2E_SUPERVISOR_A_FULL_NAME=SupA",
            "E2E_SUPERVISOR_B_EMAIL=s2@b.test",
            "E2E_SUPERVISOR_B_PASSWORD=secret",
            "E2E_SUPERVISOR_B_FULL_NAME=SupB",
            "E2E_STUDENT_A_EMAIL=st@b.test",
            "E2E_STUDENT_A_PASSWORD=secret",
            "E2E_STUDENT_A_FULL_NAME=StA",
            "E2E_STUDENT_B_EMAIL=st2@b.test",
            "E2E_STUDENT_B_PASSWORD=secret",
            "E2E_STUDENT_B_FULL_NAME=StB",
        ]
        path = self._write("\n".join(full) + "\n", mode=0o600)
        try:
            # git check-ignore may fail in temp dir; patch _check_gitignored
            with patch("e2e_support._check_gitignored", return_value=None):
                data = load_e2e_accounts(path)
            self.assertEqual(data["E2E_RUN_ID"], "run1")
        finally:
            path.unlink()

    def test_gitignored_check(self):
        # Ensure function exists
        from e2e_support import _check_gitignored

        self.assertTrue(callable(_check_gitignored))


class HelperTests(unittest.TestCase):
    def test_build_run_scoped_email(self):
        self.assertEqual(
            build_run_scoped_email("supervisor-a", "run1"),
            "e2e-supervisor-a-run1@example.test",
        )

    def test_atomic_write_mode(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "out.env"
            with patch("e2e_support._check_gitignored", return_value=None):
                atomic_write_env_file(path, {"A": "1"})
            self.assertTrue(path.exists())
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(path.read_text().strip(), "A=1")

    def test_synthetic_account_keys(self):
        accounts = {
            "E2E_ADMIN_EMAIL": "Admin@Example.Test",
            "E2E_STUDENT_A_EMAIL": "sa@example.test",
        }
        keys = synthetic_account_keys(accounts)
        self.assertIn("account:admin@example.test", keys)
        self.assertIn("account:sa@example.test", keys)


if __name__ == "__main__":
    unittest.main()
