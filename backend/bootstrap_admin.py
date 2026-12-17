"""One-time bootstrap for the initial administrator account.

This is a command-line tool only. It is not an HTTP endpoint and it
does not create default credentials. Run it once during deployment
setup, then create further users through the authenticated API.
"""

import argparse
import getpass
import sys
import threading
from typing import Any

from sqlalchemy import func, select, text

from api.dependencies import get_session_factory, shutdown_database
from api.models.user import User
from api.services.user_service import UserService

# Process-local serialization. Database-level locking is also used
# when the backend is PostgreSQL.
_bootstrap_lock = threading.Lock()


class BootstrapError(Exception):
    """Raised when administrator bootstrap cannot proceed."""


def _active_admin_count(session) -> int:
    count = session.scalar(
        select(func.count())
        .select_from(User)
        .where(User.role == "administrator", User.status == "active")
    )
    return int(count or 0)


def bootstrap_administrator(
    session_factory,
    *,
    email: str,
    full_name: str,
    password: str,
) -> Any:
    """Create the first administrator, or raise if one exists.

    The caller owns the session factory. This function owns the
    session, transaction, and cleanup for one attempt.
    """
    if not isinstance(email, str) or not email.strip():
        raise ValueError("email is required")
    if not isinstance(full_name, str) or not full_name.strip():
        raise ValueError("full_name is required")
    if not isinstance(password, str) or not password:
        raise ValueError("password is required")

    with _bootstrap_lock:
        session = session_factory()
        try:
            try:
                dialect_name = session.bind.dialect.name
            except Exception:
                dialect_name = ""
            if dialect_name == "postgresql":
                session.execute(
                    text("SELECT pg_advisory_xact_lock(850000001)")
                )

            if _active_admin_count(session) > 0:
                raise BootstrapError(
                    "An active administrator already exists."
                )

            user = UserService().create_user(
                session,
                email=email.strip(),
                full_name=full_name.strip(),
                password=password,
                role="administrator",
            )
            session.commit()
            session.refresh(user)
            return user
        except Exception:
            try:
                session.rollback()
            except Exception:
                pass
            raise
        finally:
            try:
                session.close()
            except Exception:
                pass


def _prompt_text(label: str) -> str:
    value = input(label).strip()
    if not value:
        raise ValueError(f"{label.strip()} is required")
    return value


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Create the initial administrator account."
    )
    parser.add_argument("--email", help="Administrator email address.")
    parser.add_argument("--full-name", help="Administrator full name.")
    args = parser.parse_args(argv)

    try:
        email = args.email.strip() if args.email else _prompt_text("Email: ")
        full_name = (
            args.full_name.strip()
            if args.full_name
            else _prompt_text("Full name: ")
        )
    except (EOFError, KeyboardInterrupt):
        print("Bootstrap cancelled.", file=sys.stderr)
        return 1

    try:
        password = getpass.getpass("Password: ")
        confirmation = getpass.getpass("Confirm password: ")
    except (EOFError, KeyboardInterrupt):
        print("Bootstrap cancelled.", file=sys.stderr)
        return 1

    if not password:
        print("Password is required.", file=sys.stderr)
        return 1
    if password != confirmation:
        print("Passwords do not match.", file=sys.stderr)
        return 1

    session_factory = get_session_factory()
    try:
        user = bootstrap_administrator(
            session_factory,
            email=email,
            full_name=full_name,
            password=password,
        )
    except BootstrapError as exc:
        print(f"Bootstrap failed: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"Bootstrap failed: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        # Avoid printing exception details that may include secrets.
        print(
            "Bootstrap failed: could not create the administrator.",
            file=sys.stderr,
        )
        return 1
    finally:
        shutdown_database()

    print(f"Created administrator: {user.email}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
