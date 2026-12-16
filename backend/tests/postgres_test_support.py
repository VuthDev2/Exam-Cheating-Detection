"""Opt-in PostgreSQL integration test support.

This module never connects by itself. It validates a dedicated
PostgreSQL test URL and provides small helpers for smoke tests.
It never falls back to DATABASE_URL.
"""

import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

POSTGRES_TEST_URL_ENV = "POSTGRES_TEST_DATABASE_URL"
DESTRUCTIVE_OPT_IN_ENV = "ALLOW_DESTRUCTIVE_POSTGRES_TESTS"

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _env_flag(name):
    value = os.getenv(name, "")
    return value.strip().lower() in ("1", "true", "yes", "on")


def get_postgres_test_url():
    """Return the configured PostgreSQL test URL, or None."""
    value = os.getenv(POSTGRES_TEST_URL_ENV, "")
    value = value.strip()
    if not value:
        return None
    return value


def validate_postgres_test_url(url):
    """Validate and return a dedicated PostgreSQL test URL."""
    if not isinstance(url, str) or not url.strip():
        raise ValueError(
            f"{POSTGRES_TEST_URL_ENV} is not configured."
        )
    url = url.strip()
    try:
        parsed = make_url(url)
    except Exception as exc:
        raise ValueError(
            f"{POSTGRES_TEST_URL_ENV} is not a valid SQLAlchemy URL."
        ) from exc

    if not parsed.drivername.startswith("postgresql"):
        raise ValueError(
            f"{POSTGRES_TEST_URL_ENV} must use a PostgreSQL scheme."
        )

    database_name = parsed.database or ""
    if not database_name or "_test" not in database_name.lower():
        raise ValueError(
            "PostgreSQL test database name must contain '_test'."
        )

    return url


def destructive_tests_enabled():
    """Return True only when destructive test setup is explicitly allowed."""
    return _env_flag(DESTRUCTIVE_OPT_IN_ENV)


def postgres_test_status():
    """Return (ready, reason, url) without connecting."""
    url = get_postgres_test_url()
    if url is None:
        return False, f"{POSTGRES_TEST_URL_ENV} is not configured.", None

    try:
        validated = validate_postgres_test_url(url)
    except ValueError as exc:
        return False, str(exc), None

    if not destructive_tests_enabled():
        return (
            False,
            f"{DESTRUCTIVE_OPT_IN_ENV} is not enabled.",
            validated,
        )

    return True, "PostgreSQL test configuration is valid.", validated


def make_postgres_engine(database_url):
    """Create an engine for a validated PostgreSQL test URL."""
    validated = validate_postgres_test_url(database_url)
    return create_engine(validated, pool_pre_ping=True)


def make_postgres_session_factory(engine):
    """Create a session factory bound to one engine."""
    return sessionmaker(bind=engine, expire_on_commit=False)


def apply_postgres_migrations(database_url):
    """Run Alembic migrations against the validated test database."""
    validated = validate_postgres_test_url(database_url)
    env = dict(os.environ)
    env["DATABASE_URL"] = validated
    python_path = str(BACKEND_DIR)
    existing_python_path = env.get("PYTHONPATH", "")
    if existing_python_path:
        env["PYTHONPATH"] = (
            python_path + os.pathsep + existing_python_path
        )
    else:
        env["PYTHONPATH"] = python_path

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            "alembic.ini",
            "upgrade",
            "head",
        ],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(
            "Alembic migration failed for the PostgreSQL test database: "
            + (detail or "unknown error")
        )


def postgres_table_names(engine):
    """Return the set of table names in the connected database."""
    with engine.connect():
        return set(inspect(engine).get_table_names())


def run_postgres_smoke_query(engine):
    """Run a trivial query and return its scalar result."""
    with engine.connect() as connection:
        return connection.execute(text("SELECT 1")).scalar()