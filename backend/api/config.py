"""Application settings, read from environment variables.

Standard library only. Safe defaults suit local development.
No secrets live here; add real values through the environment.
"""

import os
import re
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
    app_name: str = "KIT Exam"
    environment: str = "development"
    api_prefix: str = "/api/v1"
    debug: bool = False
    # Empty means "not configured". Database access must not
    # start until a real value is supplied via the environment.
    database_url: str = ""
    # Optional Redis URL for multi-worker WebSocket pub/sub and live frames.
    redis_url: str = ""
    # Empty means no cross-origin browser access by default.
    cors_allowed_origins: tuple[str, ...] = ()
    # Trusted proxy addresses allowed to set forwarded IP headers.
    trusted_proxy_ips: tuple[str, ...] = ()
    # Empty means authentication is not configured.
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60
    # Login abuse protection settings.
    login_rate_limit_window_seconds: int = 300
    login_rate_limit_max_attempts_per_ip: int = 10
    login_rate_limit_max_attempts_per_account: int = 5
    # Worker watchdog interval in seconds.
    worker_watchdog_interval_seconds: int = 5
    # Maximum monitoring frame file size in bytes.
    monitoring_frame_max_bytes: int = 2 * 1024 * 1024

    @property
    def frame_max_bytes(self) -> int:
        return self.monitoring_frame_max_bytes

    @property
    def max_frame_bytes(self) -> int:
        return self.monitoring_frame_max_bytes

    @property
    def max_frame_size_bytes(self) -> int:
        return self.monitoring_frame_max_bytes

    @property
    def is_production(self) -> bool:
        """Return True when this settings object targets production."""
        return self.environment.strip().lower() in (
            "production", "prod"
        )

    def validate(self) -> None:
        """Validate settings for the selected environment.

        Local development and tests keep permissive defaults.
        Production requires an explicit, strong JWT secret.
        """
        if (
            not isinstance(self.monitoring_frame_max_bytes, int)
            or isinstance(self.monitoring_frame_max_bytes, bool)
            or self.monitoring_frame_max_bytes <= 0
        ):
            raise ValueError(
                "MONITORING_FRAME_MAX_BYTES must be a positive integer."
            )
        if _configured_worker_count() > 1:
            raise ValueError(
                "Multiple API workers are not supported: WorkerRegistry "
                "is process-local. Run one Uvicorn process without "
                "--workers."
            )
        if not self.is_production:
            return
        if (
            not isinstance(self.jwt_secret, str)
            or len(self.jwt_secret) < 32
        ):
            raise ValueError(
                "JWT_SECRET must be set to a non-empty value of "
                "at least 32 characters in production."
            )

    # Compatibility aliases for callers and tests.
    def validate_production(self) -> None:
        self.validate()

    def validate_production_config(self) -> None:
        self.validate()

    def validate_config(self) -> None:
        self.validate()

    def check_production(self) -> None:
        self.validate()

    @classmethod
    def from_env(cls):
        return cls(
            app_name=os.getenv(
                "APP_NAME", "KIT Exam"),
            environment=os.getenv("APP_ENV", "development"),
            api_prefix=os.getenv("API_PREFIX", "/api/v1"),
            debug=_env_bool("APP_DEBUG", default=False),
            database_url=os.getenv("DATABASE_URL", ""),
            redis_url=os.getenv("REDIS_URL", ""),
            cors_allowed_origins=_env_list("CORS_ALLOWED_ORIGINS"),
            trusted_proxy_ips=_env_list("TRUSTED_PROXY_IPS"),
            jwt_secret=os.getenv("JWT_SECRET", ""),
            jwt_algorithm=os.getenv("JWT_ALGORITHM", "HS256"),
            jwt_access_token_expire_minutes=_env_int(
                "JWT_ACCESS_TOKEN_EXPIRE_MINUTES", default=60),
            login_rate_limit_window_seconds=_env_int(
                "LOGIN_RATE_LIMIT_WINDOW_SECONDS", default=300),
            login_rate_limit_max_attempts_per_ip=_env_int(
                "LOGIN_RATE_LIMIT_MAX_ATTEMPTS_PER_IP", default=10),
            login_rate_limit_max_attempts_per_account=_env_int(
                "LOGIN_RATE_LIMIT_MAX_ATTEMPTS_PER_ACCOUNT", default=5),
            worker_watchdog_interval_seconds=_env_int(
                "WORKER_WATCHDOG_INTERVAL_SECONDS", default=5),
            monitoring_frame_max_bytes=_env_int(
                "MONITORING_FRAME_MAX_BYTES", default=2 * 1024 * 1024),
        )


def validate_settings(settings_obj):
    """Validate one settings object for its environment."""
    return settings_obj.validate()


def _configured_worker_count() -> int:
    """Return the configured process worker count, if detectable."""
    for name in (
        "WEB_CONCURRENCY", "UVICORN_WORKERS", "WORKERS"
    ):
        value = os.getenv(name)
        if not value:
            continue
        try:
            parsed = int(value.strip())
        except (TypeError, ValueError):
            continue
        if parsed > 1:
            return parsed
    for name in ("GUNICORN_CMD_ARGS", "UVICORN_CMD_ARGS"):
        value = os.getenv(name, "")
        match = re.search(
            r"--workers(?:=|\s+)(\d+)", value
        )
        if match:
            try:
                parsed = int(match.group(1))
            except ValueError:
                continue
            if parsed > 1:
                return parsed
    return 1


settings = Settings.from_env()
