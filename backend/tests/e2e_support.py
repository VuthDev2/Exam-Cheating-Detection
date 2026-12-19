"""Safe helpers for the isolated end-to-end test server and seeder."""

from __future__ import annotations

import os
import platform
import re
import stat
import subprocess
from pathlib import Path
from typing import Any

from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parents[1]
ENV_FILE = BACKEND_DIR / ".env.e2e"
ACCOUNTS_FILE = BACKEND_DIR / ".env.e2e.accounts"

E2E_DATABASE_NAME = "exam_monitoring_e2e_test"
E2E_DATABASE_USER = "exam_monitoring_e2e_user"
E2E_HOST = "127.0.0.1"
E2E_PORT = 5432

RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$")

REQUIRED_ACCOUNT_KEYS = (
    "E2E_RUN_ID",
    "E2E_ADMIN_EMAIL",
    "E2E_ADMIN_PASSWORD",
    "E2E_ADMIN_FULL_NAME",
    "E2E_SUPERVISOR_A_EMAIL",
    "E2E_SUPERVISOR_A_PASSWORD",
    "E2E_SUPERVISOR_A_FULL_NAME",
    "E2E_SUPERVISOR_B_EMAIL",
    "E2E_SUPERVISOR_B_PASSWORD",
    "E2E_SUPERVISOR_B_FULL_NAME",
    "E2E_STUDENT_A_EMAIL",
    "E2E_STUDENT_A_PASSWORD",
    "E2E_STUDENT_A_FULL_NAME",
    "E2E_STUDENT_B_EMAIL",
    "E2E_STUDENT_B_PASSWORD",
    "E2E_STUDENT_B_FULL_NAME",
)

OPTIONAL_DISABLED_STUDENT_KEYS = (
    "E2E_DISABLED_STUDENT_EMAIL",
    "E2E_DISABLED_STUDENT_PASSWORD",
    "E2E_DISABLED_STUDENT_FULL_NAME",
)

MANIFEST_ID_KEYS = (
    "E2E_ADMIN_USER_ID",
    "E2E_SUPERVISOR_A_USER_ID",
    "E2E_SUPERVISOR_B_USER_ID",
    "E2E_STUDENT_A_USER_ID",
    "E2E_STUDENT_B_USER_ID",
    "E2E_DISABLED_STUDENT_USER_ID",
    "E2E_EXAM_A_ID",
    "E2E_EXAM_B_ID",
    "E2E_SESSION_A_ID",
    "E2E_SESSION_B_ID",
    "E2E_PARTICIPANT_A_ID",
    "E2E_PARTICIPANT_B_ID",
)


def _read_env_file(path: Path) -> dict[str, str]:
    if not path.is_file():
        raise RuntimeError(f"{path.name} is missing")
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            raise RuntimeError("empty key in env file")
        if key in values:
            raise RuntimeError(f"duplicate key: {key}")
        values[key] = value
    return values


def load_e2e_database_url() -> str:
    values = _read_env_file(ENV_FILE)
    url = values.get("POSTGRES_E2E_DATABASE_URL")
    if not url:
        raise RuntimeError("POSTGRES_E2E_DATABASE_URL is not configured")
    return validate_e2e_database_url(url)


def validate_e2e_database_url(url: str) -> str:
    if not isinstance(url, str) or not url.strip():
        raise RuntimeError("E2E database URL must be a non-empty string")
    parsed = make_url(url.strip())
    if not parsed.drivername.startswith("postgresql"):
        raise RuntimeError("E2E database URL must use PostgreSQL")
    if parsed.host != E2E_HOST:
        raise RuntimeError("E2E database host must be 127.0.0.1")
    if parsed.port != E2E_PORT:
        raise RuntimeError("E2E database port must be 5432")
    if parsed.database != E2E_DATABASE_NAME:
        raise RuntimeError("E2E database name must be exam_monitoring_e2e_test")
    if parsed.username != E2E_DATABASE_USER:
        raise RuntimeError("E2E database user must be exam_monitoring_e2e_user")
    return url.strip()


def _actual_database_identity(url: str) -> tuple[str, str, str, int]:
    from sqlalchemy import create_engine, text

    engine = create_engine(url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            row = connection.execute(
                text(
                    "SELECT current_database(), current_user, "
                    "COALESCE(host(inet_server_addr()), ''), "
                    "inet_server_port()"
                )
            ).fetchone()
            if row is None:
                raise RuntimeError("database identity query returned no row")
            db_name, db_user, host, port = row
            return str(db_name), str(db_user), str(host), int(port)
    finally:
        engine.dispose()


def verify_e2e_database_identity(database_url: str | None = None) -> str:
    """Validate configuration and actual PostgreSQL identity. Fail closed."""
    url = database_url if database_url is not None else load_e2e_database_url()
    url = validate_e2e_database_url(url)
    actual_db, actual_user, actual_host, actual_port = _actual_database_identity(url)
    if actual_db != E2E_DATABASE_NAME:
        raise RuntimeError(
            f"E2E database identity mismatch: database={actual_db}"
        )
    if actual_user != E2E_DATABASE_USER:
        raise RuntimeError(
            f"E2E database identity mismatch: user={actual_user}"
        )
    if actual_host != E2E_HOST:
        raise RuntimeError(
            f"E2E database identity mismatch: host={actual_host}"
        )
    if actual_port != E2E_PORT:
        raise RuntimeError(
            f"E2E database identity mismatch: port={actual_port}"
        )
    return url


def assert_e2e_database_identity(database_url: str | None = None) -> str:
    """Alias used by seeder transaction boundaries."""
    return verify_e2e_database_identity(database_url)


def make_e2e_engine(database_url: str | None = None):
    from sqlalchemy import create_engine

    url = verify_e2e_database_identity(database_url)
    return create_engine(url, pool_pre_ping=True)


def make_e2e_session_factory(database_url: str | None = None):
    from sqlalchemy.orm import sessionmaker

    engine = make_e2e_engine(database_url)
    return sessionmaker(bind=engine, expire_on_commit=False), engine


def make_e2e_settings():
    import os

    url = load_e2e_database_url()
    os.environ["DATABASE_URL"] = url
    os.environ.setdefault(
        "JWT_SECRET", "e2e-test-jwt-secret-at-least-32-characters-long"
    )
    from api.config import Settings

    return Settings(
        app_name="E2E Test App",
        environment="development",
        api_prefix="/api/v1",
        debug=False,
        database_url=url,
        jwt_secret=os.environ["JWT_SECRET"],
        jwt_algorithm="HS256",
        jwt_access_token_expire_minutes=60,
        worker_watchdog_interval_seconds=5,
    )


def e2e_fake_worker_factory():
    from tests.api_integration_support import FakeWorker

    return lambda monitoring_session_id, **kwargs: FakeWorker()


def validate_run_id(run_id: str) -> str:
    if not isinstance(run_id, str) or not RUN_ID_PATTERN.fullmatch(run_id):
        raise ValueError("run ID is invalid")
    return run_id


def _check_file_permissions(path: Path) -> None:
    if platform.system() == "Windows":
        return
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode != 0o600:
        raise RuntimeError(
            f"{path.name} must have mode 0600, found {oct(mode)}"
        )


def _check_gitignored(path: Path) -> None:
    try:
        result = subprocess.run(
            ["git", "check-ignore", "-q", str(path)],
            cwd=str(BACKEND_DIR.parent),
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        return
    if result.returncode != 0:
        raise RuntimeError(f"{path.name} is not Git-ignored")


def load_e2e_accounts(path: str | Path | None = None) -> dict[str, str]:
    """Load and validate the protected E2E account manifest."""
    target = Path(path) if path is not None else ACCOUNTS_FILE
    if not target.is_file():
        raise RuntimeError(f"{target.name} is missing")
    _check_file_permissions(target)
    _check_gitignored(target)
    values = _read_env_file(target)

    for key in REQUIRED_ACCOUNT_KEYS:
        if key not in values:
            raise RuntimeError(f"missing required key: {key}")
        if not values[key].strip():
            raise RuntimeError(f"empty value for key: {key}")

    for key, value in values.items():
        if key.endswith("_PASSWORD") and not value.strip():
            raise RuntimeError(f"empty password for key: {key}")

    if "E2E_RUN_ID" in values:
        validate_run_id(values["E2E_RUN_ID"])

    # Disabled student is optional but must be complete when present.
    disabled_present = any(
        key in values for key in OPTIONAL_DISABLED_STUDENT_KEYS
    )
    if disabled_present:
        for key in OPTIONAL_DISABLED_STUDENT_KEYS:
            if key not in values or not values[key].strip():
                raise RuntimeError(
                    f"missing required key: {key}"
                )
        # Password already checked by suffix rule.

    return values


def atomic_write_env_file(path: str | Path, values: dict[str, str]) -> None:
    """Atomically write an env-style file with mode 0600."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"{key}={value}" for key, value in values.items()]
    content = "\n".join(lines) + "\n"
    tmp = target.with_suffix(target.suffix + ".tmp")
    fd = os.open(
        str(tmp),
        os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
        0o600,
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, target)
        os.chmod(target, 0o600)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def build_run_scoped_email(role_key: str, run_id: str) -> str:
    validate_run_id(run_id)
    return f"e2e-{role_key}-{run_id}@example.test"


def synthetic_account_keys(accounts: dict[str, str]) -> list[str]:
    keys = []
    for field in (
        "E2E_ADMIN_EMAIL",
        "E2E_SUPERVISOR_A_EMAIL",
        "E2E_SUPERVISOR_B_EMAIL",
        "E2E_STUDENT_A_EMAIL",
        "E2E_STUDENT_B_EMAIL",
        "E2E_DISABLED_STUDENT_EMAIL",
    ):
        email = accounts.get(field)
        if email:
            keys.append(f"account:{email.strip().lower()}")
    return keys
