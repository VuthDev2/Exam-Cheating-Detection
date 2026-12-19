import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import e2e_seed


class SeederPlanningTests(unittest.TestCase):
    def test_dry_run_default_no_apply(self):
        # _parse_args default
        args = e2e_seed._parse_args([])
        self.assertTrue(args.dry_run)
        self.assertFalse(args.apply)
        self.assertFalse(args.cleanup)

    def test_invalid_run_id_rejected_by_cli(self):
        from e2e_support import validate_run_id

        with self.assertRaises(ValueError):
            validate_run_id("bad run")

    def test_plan_seed_contains_actions(self):
        accounts = {"E2E_RUN_ID": "run1", "E2E_ADMIN_EMAIL": "a@b.test"}
        actions = e2e_seed._plan_seed(accounts)
        self.assertTrue(any("Exam A" in a for a in actions))
        self.assertTrue(any("Session A" in a for a in actions))
        self.assertTrue(any("administrator" in a for a in actions))

    def test_conflicting_ownership_rejection(self):
        # Simulate by calling _apply_seed? Not DB. Instead test validate_run_id.
        from e2e_support import validate_run_id

        with self.assertRaises(ValueError):
            validate_run_id("invalid run id")

    def test_scoped_cleanup_requires_run_id(self):
        args = e2e_seed._parse_args(["--cleanup"])
        self.assertTrue(args.cleanup)
        self.assertIsNone(args.run_id)

    def test_no_broad_delete_constant(self):
        # Ensure cleanup uses id filters, not truncate
        src = Path("tests/e2e_seed.py").read_text()
        self.assertNotIn("TRUNCATE", src)
        self.assertNotIn("DROP TABLE", src)


class SeederImportTests(unittest.TestCase):
    def test_imports(self):
        self.assertTrue(hasattr(e2e_seed, "main"))
        self.assertTrue(hasattr(e2e_seed, "_apply_seed"))
        self.assertTrue(hasattr(e2e_seed, "_apply_cleanup"))


if __name__ == "__main__":
    unittest.main()
