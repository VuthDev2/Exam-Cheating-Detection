"""Application settings, read from environment variables.

Standard library only. Safe defaults suit local development.
No secrets live here; add real values through the environment.
"""

import os
from dataclasses import dataclass


def _env_bool(name, default=False):
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _env_list(name):
    """Read a comma-separated environment list as a tuple."""
    value = os.getenv(name, "")
    return tuple(
        part.strip() for part in value.split(",") if part.strip()
    )


def _env_int(name, default=0):
    value = os.getenv(name)
    if value is None:
        return default
    try:
        return int(value.strip())
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Settings:
    app_name: str = "Online Exam Monitoring Platform"
    environment: str = "development"
    api_prefix: str = "/api/v1"
    debug: bool = False
    # Empty means "not configured". Database access must not
    # start until a real value is supplied via the environment.
    database_url: str = ""
    # Empty means no cross-origin browser access by default.
    cors_allowed_origins: tuple[str, ...] = ()
    # Empty means authentication is not configured.
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60

    @classmethod
    def from_env(cls):
        return cls(
            app_name=os.getenv(
                "APP_NAME", "Online Exam Monitoring Platform"),
            environment=os.getenv("APP_ENV", "development"),
            api_prefix=os.getenv("API_PREFIX", "/api/v1"),
            debug=_env_bool("APP_DEBUG", default=False),
            database_url=os.getenv("DATABASE_URL", ""),
            cors_allowed_origins=_env_list("CORS_ALLOWED_ORIGINS"),
            jwt_secret=os.getenv("JWT_SECRET", ""),
            jwt_algorithm=os.getenv("JWT_ALGORITHM", "HS256"),
            jwt_access_token_expire_minutes=_env_int(
                "JWT_ACCESS_TOKEN_EXPIRE_MINUTES", default=60),
        )


settings = Settings.from_env()
