"""Password hashing and JWT helpers (Stage 8.4-D).

Argon2id is used for passwords. HS256 is the only allowed JWT
algorithm. No secrets are stored here; callers pass them in.
"""

from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

# Argon2id is the argon2-cffi default type.
_password_hasher = PasswordHasher()

# Only this algorithm is ever accepted for signing or verifying.
ALLOWED_ALGORITHMS = frozenset({"HS256"})

# A hash used to keep login timing similar for unknown emails.
_DUMMY_PASSWORD_HASH = _password_hasher.hash("dummy-password-for-timing")


def hash_password(password: str) -> str:
    """Return an Argon2id hash for a non-empty password."""
    if not isinstance(password, str) or not password:
        raise ValueError("password must be non-empty text")
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Return True only when the password matches the hash."""
    if not isinstance(password, str) or not isinstance(password_hash, str):
        return False
    try:
        return _password_hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def dummy_password_hash() -> str:
    """Return a hash for timing-equalization on unknown emails."""
    return _DUMMY_PASSWORD_HASH


def create_access_token(
    *,
    subject: str,
    secret: str,
    algorithm: str = "HS256",
    expires_minutes: int = 60,
    jti: str | None = None,
) -> str:
    """Sign a short-lived access token for one subject (user id)."""
    if algorithm not in ALLOWED_ALGORITHMS:
        raise ValueError("unsupported JWT algorithm")
    if not isinstance(secret, str) or not secret:
        raise ValueError("JWT secret is required")
    if not isinstance(subject, str) or not subject:
        raise ValueError("token subject is required")

    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=expires_minutes)).timestamp()),
    }
    if jti:
        payload["jti"] = jti
    return jwt.encode(payload, secret, algorithm=algorithm)


def decode_access_token(
    token: str, *, secret: str, algorithm: str = "HS256"
) -> dict:
    """Decode and validate an access token. Raises on any failure."""
    if algorithm not in ALLOWED_ALGORITHMS:
        raise ValueError("unsupported JWT algorithm")
    if not isinstance(secret, str) or not secret:
        raise ValueError("JWT secret is required")
    if not isinstance(token, str) or not token:
        raise ValueError("token is required")
    # algorithms is an explicit allowlist; never trust the token header.
    return jwt.decode(token, secret, algorithms=[algorithm])
