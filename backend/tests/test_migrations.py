"""Stage 8.3-E3: Alembic migration structure tests.

These tests are static: they load the migration module and the
Alembic configuration without connecting to any database. The
live PostgreSQL upgrade/downgrade verification is done manually
against a throwaway cluster and reported in the stage report.
"""

import importlib.util
import os
import unittest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSIONS_DIR = os.path.join(BACKEND_DIR, "alembic", "versions")
MIGRATION_FILE = os.path.join(VERSIONS_DIR, "8e6957814351_initial_schema.py")

EXPECTED_TABLES = {
    "users",
    "auth_sessions",
    "exams",
    "exam_answers",
    "exam_attempt_grades",
    "exam_grade_audit_logs",
    "exam_attempts",
    "exam_question_grades",
    "exam_result_publications",
    "exam_results",
    "exam_questions",
    "exam_question_correct_answers",
    "exam_question_options",
    "exam_sessions",
    "participants",
    "monitoring_sessions",
    "monitoring_events",
    "supervisor_reviews",
    "login_attempts",
    "monitoring_notice_acknowledgements",
    "monitoring_data_access_audits",
    "retention_policies",
    "exam_session_supervisors",
    "question_bank_items",
}

INITIAL_TABLES = {
    "users",
    "exams",
    "exam_sessions",
    "participants",
    "monitoring_sessions",
    "monitoring_events",
    "supervisor_reviews",
}


def load_migration():
    spec = importlib.util.spec_from_file_location(
        "initial_migration", MIGRATION_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def migration_source():
    with open(MIGRATION_FILE, encoding="utf-8") as handle:
        return handle.read()


class AlembicConfigTests(unittest.TestCase):

    def test_config_loads_and_registers_models(self):
        from alembic.config import Config

        config = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
        self.assertEqual(
            config.get_main_option("script_location"), "alembic")

        # env.py imports cleanly (it does not connect on import
        # beyond Alembic's own context setup, and it reads the
        # URL only when migrations actually run).
        import api.models
        self.assertEqual(
            set(api.models.Base.metadata.tables), EXPECTED_TABLES)

    def test_env_py_uses_app_settings_without_hardcoded_url(self):
        env_path = os.path.join(BACKEND_DIR, "alembic", "env.py")
        with open(env_path, encoding="utf-8") as handle:
            source = handle.read()
        self.assertIn("from api.config import settings", source)
        self.assertIn("compare_type = True", source)
        self.assertNotIn("postgresql://", source)
        self.assertNotIn("postgres:", source)


class InitialMigrationTests(unittest.TestCase):

    def test_revision_has_no_parent(self):
        module = load_migration()
        self.assertEqual(module.revision, "8e6957814351")
        self.assertIsNone(module.down_revision)

    def test_all_seven_tables_created(self):
        source = migration_source()
        for table in INITIAL_TABLES:
            self.assertIn(f"'{table}'", source)

    def test_composite_review_fk_present(self):
        source = migration_source()
        self.assertIn("fk_supervisor_reviews_event_session", source)
        self.assertIn("'monitoring_events.id'", source)
        self.assertIn(
            "'monitoring_events.monitoring_session_id'", source)

    def test_required_constraints_present(self):
        source = migration_source()
        for name in (
            "uq_participants_session_student",
            "uq_monitoring_events_id_session",
            "ck_monitoring_events_confidence_range",
            "ck_monitoring_events_face_count_nonnegative",
            "ix_monitoring_events_session_occurred",
            "ix_exam_sessions_exam_start",
        ):
            self.assertIn(name, source)

    def test_uuid_columns_use_postgresql_type(self):
        source = migration_source()
        self.assertIn("postgresql.UUID(as_uuid=True)", source)
        # Autogeneration against SQLite renders UUIDs as String;
        # the reviewed migration must not keep that mistake.
        self.assertNotIn("sa.Column('id', sa.String()", source)

    def test_no_prohibited_content(self):
        source = migration_source().lower()
        self.assertNotIn("confirmed_misconduct", source)
        self.assertNotIn("review_status", source)


class SupervisorAssignmentMigrationTests(unittest.TestCase):

    def _load(self):
        path = os.path.join(
            VERSIONS_DIR, "d4e5f6a7b8c9_exam_session_supervisors.py"
        )
        spec = importlib.util.spec_from_file_location(
            "supervisor_assignment_migration", path
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module, path

    def test_revision_chain(self):
        module, _path = self._load()
        self.assertEqual(module.revision, "d4e5f6a7b8c9")
        self.assertEqual(module.down_revision, "b2c3d4e5f6a7")

    def test_table_constraints_and_indexes(self):
        _module, path = self._load()
        with open(path, encoding="utf-8") as handle:
            source = handle.read()
        for name in (
            "exam_session_supervisors",
            "uq_exam_session_supervisors_active",
            "ix_exam_session_supervisors_session",
            "ix_exam_session_supervisors_supervisor_active",
            "ck_exam_session_supervisors_unassign_after_assign",
            "assigned_by",
            "assigned_at",
            "unassigned_by",
            "unassigned_at",
            "postgresql.UUID(as_uuid=True)",
        ):
            self.assertIn(name, source)
        self.assertNotIn("confirmed_misconduct", source.lower())


class ResultPublicationMigrationTests(unittest.TestCase):

    def _load(self):
        path = os.path.join(
            VERSIONS_DIR, "k1f2g3h4i5j6_result_publication.py"
        )
        spec = importlib.util.spec_from_file_location(
            "result_publication_migration", path
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module, path

    def test_revision_chain(self):
        module, _path = self._load()
        self.assertEqual(module.revision, "k1f2g3h4i5j6")
        self.assertEqual(module.down_revision, "j0e1f2g3h4i5")

    def test_tables_columns_and_constraints(self):
        _module, path = self._load()
        with open(path, encoding="utf-8") as handle:
            source = handle.read()
        for name in (
            "exam_results",
            "exam_result_publications",
            "uq_exam_results_attempt",
            "ix_exam_results_attempt_id",
            "ix_exam_result_publications_result_id",
            "awarded_marks",
            "max_marks",
            "percentage",
            "needs_review",
            "snapshot",
            "finalized_at",
            "finalized_by",
            "published_at",
            "published_by",
            "result_id",
            "postgresql.JSONB()",
            "postgresql.UUID(as_uuid=True)",
        ):
            self.assertIn(name, source)

    def test_upgrade_and_downgrade_match(self):
        _module, path = self._load()
        with open(path, encoding="utf-8") as handle:
            source = handle.read()
        upgrade, downgrade = source.split("def downgrade()")
        for table in ("exam_results", "exam_result_publications"):
            self.assertIn(f'op.create_table(\n        "{table}"', upgrade)
            self.assertIn(f'op.drop_table("{table}")', downgrade)
        self.assertNotIn("confirmed_misconduct", source.lower())


if __name__ == "__main__":
    unittest.main()
