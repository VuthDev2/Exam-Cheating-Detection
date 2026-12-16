"""Opt-in PostgreSQL smoke test.

This test is skipped unless POSTGRES_TEST_DATABASE_URL is configured,
validated, and ALLOW_DESTRUCTIVE_POSTGRES_TESTS is enabled. It never
uses DATABASE_URL.
"""

import unittest

from sqlalchemy import text

from tests.postgres_test_support import (
    apply_postgres_migrations,
    make_postgres_engine,
    make_postgres_session_factory,
    postgres_table_names,
    postgres_test_status,
    run_postgres_smoke_query,
    validate_postgres_test_url,
)

import api.models  # noqa: F401
from api.models.base import Base

READY, REASON, TEST_URL = postgres_test_status()

EXPECTED_TABLES = set(Base.metadata.tables)


@unittest.skipUnless(READY, REASON)
class PostgresSmokeTests(unittest.TestCase):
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

    def test_connection_succeeds(self):
        result = run_postgres_smoke_query(self.engine)
        self.assertEqual(result, 1)

    def test_dialect_is_postgresql(self):
        with self.engine.connect() as connection:
            self.assertEqual(connection.dialect.name, "postgresql")

    def test_expected_tables_exist(self):
        tables = postgres_table_names(self.engine)
        self.assertTrue(EXPECTED_TABLES.issubset(tables))

    def test_session_can_open_and_close(self):
        session = self.Session()
        try:
            result = session.execute(text("SELECT 1")).scalar()
            self.assertEqual(result, 1)
        finally:
            session.close()


if __name__ == "__main__":
    unittest.main()