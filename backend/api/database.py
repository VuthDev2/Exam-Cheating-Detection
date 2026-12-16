"""Database engine and session factories (SQLAlchemy 2.x, sync).

Nothing connects at import time. An engine is built only when a
caller asks for one, and building it still does not open a
connection — SQLAlchemy connects on first use. Access without a
configured DATABASE_URL fails with a clear error instead.
"""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from api.config import settings


class DatabaseNotConfiguredError(RuntimeError):
    """Raised when database access is requested without a URL."""


def get_database_url():
    """Return the configured URL, or raise if it is missing."""
    url = settings.database_url.strip()
    if not url:
        raise DatabaseNotConfiguredError(
            "DATABASE_URL is not configured. "
            "Set the DATABASE_URL environment variable before "
            "using the database."
        )
    return url


def make_engine(database_url=None):
    """Create a sync engine. Does not connect yet."""
    url = database_url if database_url is not None else get_database_url()
    return create_engine(url, pool_pre_ping=True)


def make_session_factory(engine):
    """Create a session factory bound to one engine."""
    return sessionmaker(bind=engine, expire_on_commit=False)
