"""Security helpers for encryption, masking, RBAC, and JWT auth."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import uuid
import base64
from datetime import datetime, timedelta, timezone
from typing import Any

from cryptography.fernet import Fernet
import jwt

from backend.common.logger import get_logger

logger = get_logger("security")
_fernet_instance: Fernet | None = None
DEFAULT_JWT_EXPIRE_MINUTES = 60
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", str(DEFAULT_JWT_EXPIRE_MINUTES)))
JWT_REFRESH_EXPIRE_MINUTES = int(os.getenv("JWT_REFRESH_EXPIRE_MINUTES", "4320"))


def _derive_fernet_key(seed: str) -> bytes:
    return base64.urlsafe_b64encode(hashlib.sha256(seed.encode()).digest())


def _get_fernet() -> Fernet:
    global _fernet_instance
    if _fernet_instance is None:
        key = os.getenv("ENCRYPTION_KEY")
        if key:
            raw_key = key.encode() if isinstance(key, str) else key
        else:
            secret = os.getenv("SECRET_KEY")
            if secret:
                logger.warning("ENCRYPTION_KEY not set, deriving a stable key from SECRET_KEY. Set ENCRYPTION_KEY for production.")
                raw_key = _derive_fernet_key(secret)
            else:
                logger.warning("ENCRYPTION_KEY and SECRET_KEY are not set; using ephemeral key.")
                raw_key = Fernet.generate_key()
        _fernet_instance = Fernet(raw_key)
    return _fernet_instance


def encrypt_field(plaintext: str) -> str:
    return _get_fernet().encrypt(plaintext.encode()).decode()


def decrypt_field(ciphertext: str) -> str:
    return _get_fernet().decrypt(ciphertext.encode()).decode()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def hash_password(password: str, iterations: int = 390000) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), iterations).hex()
    return f"pbkdf2_sha256${iterations}${salt}${digest}"


def verify_password(password: str, encoded_hash: str) -> bool:
    try:
        algorithm, iterations_text, salt, expected_digest = encoded_hash.split("$", 3)
    except ValueError:
        return False
    if algorithm != "pbkdf2_sha256":
        return False
    computed_digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode(),
        bytes.fromhex(salt),
        int(iterations_text),
    ).hex()
    return hmac.compare_digest(computed_digest, expected_digest)


def generate_api_key(prefix: str = "da") -> str:
    return f"{prefix}_{secrets.token_urlsafe(32)}"


def mask_sensitive(value: str, visible_chars: int = 4) -> str:
    if len(value) <= visible_chars:
        return "*" * len(value)
    return "*" * (len(value) - visible_chars) + value[-visible_chars:]


def _jwt_secret() -> str:
    secret = os.getenv("SECRET_KEY")
    if not secret:
        raise ValueError("SECRET_KEY is required for JWT auth.")
    app_env = os.getenv("APP_ENV", "development").lower()
    if len(secret) < 32:
        if app_env in {"development", "dev", "local"}:
            logger.warning("SECRET_KEY is shorter than 32 characters; authentication remains development-only.")
        else:
            raise ValueError("SECRET_KEY must be at least 32 characters in production.")
    return secret


def _access_token_expiry_minutes() -> int:
    app_env = os.getenv("APP_ENV", "development").lower()
    if app_env in {"development", "dev", "local"} and JWT_EXPIRE_MINUTES > DEFAULT_JWT_EXPIRE_MINUTES:
        logger.warning("JWT_EXPIRE_MINUTES capped to %s minutes in development.", DEFAULT_JWT_EXPIRE_MINUTES)
        return DEFAULT_JWT_EXPIRE_MINUTES
    return JWT_EXPIRE_MINUTES


def create_access_token(
    subject: str,
    expires_minutes: int | None = None,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    expire_delta = timedelta(minutes=expires_minutes or _access_token_expiry_minutes())
    payload: dict[str, Any] = {
        "sub": subject,
        "iat": int(now.timestamp()),
        "exp": int((now + expire_delta).timestamp()),
        "jti": str(uuid.uuid4()),
        "typ": "access",
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, _jwt_secret(), algorithm=JWT_ALGORITHM)


def create_refresh_token(
    subject: str,
    expires_minutes: int | None = None,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    expire_delta = timedelta(minutes=expires_minutes or JWT_REFRESH_EXPIRE_MINUTES)
    payload: dict[str, Any] = {
        "sub": subject,
        "iat": int(now.timestamp()),
        "exp": int((now + expire_delta).timestamp()),
        "jti": str(uuid.uuid4()),
        "typ": "refresh",
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, _jwt_secret(), algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    return jwt.decode(token, _jwt_secret(), algorithms=[JWT_ALGORITHM])


def get_token_expiry_seconds(claims: dict[str, Any]) -> int:
    exp = int(claims.get("exp") or 0)
    now = int(datetime.now(timezone.utc).timestamp())
    return max(exp - now, 0)


def extract_bearer_token(authorization_header: str | None) -> str | None:
    if not authorization_header:
        return None
    scheme, _, token = authorization_header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    return token.strip()


def build_auth_claims(username: str, role: str = "admin") -> dict[str, Any]:
    return {"username": username, "role": role}


class RBACChecker:
    def __init__(self) -> None:
        self._permissions: dict[str, set[str]] = {}

    def grant(self, role: str, permissions: list[str]) -> None:
        self._permissions.setdefault(role, set()).update(permissions)

    def revoke(self, role: str, permissions: list[str] | None = None) -> None:
        if permissions is None:
            self._permissions.pop(role, None)
        elif role in self._permissions:
            self._permissions[role] -= set(permissions)

    def check(self, role: str, permission: str) -> bool:
        return permission in self._permissions.get(role, set())

    def get_permissions(self, role: str) -> set[str]:
        return self._permissions.get(role, set()).copy()
