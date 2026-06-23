"""JWT auth helpers for FastAPI dependencies."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import Depends, Header, HTTPException, status

from backend.api.dependencies import is_access_token_revoked
from backend.common.security import RBACChecker
from backend.common.security import decode_access_token, extract_bearer_token, hash_token


@dataclass(frozen=True)
class AuthenticatedUser:
    subject: str
    user_id: str | None = None
    username: str | None = None
    role: str | None = None
    claims: dict[str, Any] | None = None


_RBAC = RBACChecker()
_DEFAULT_ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {
    "admin": (
        "cleaning:read",
        "cleaning:execute",
        "data_sources:read",
        "data_sources:write",
        "monitor:read",
        "monitor:manage",
        "rules:read",
        "rules:manage",
    ),
    "operator": (
        "cleaning:read",
        "cleaning:execute",
        "data_sources:read",
        "data_sources:write",
        "monitor:read",
        "monitor:manage",
        "rules:read",
    ),
    "viewer": (
        "cleaning:read",
        "data_sources:read",
        "monitor:read",
        "rules:read",
    ),
}
for role_name, permissions in _DEFAULT_ROLE_PERMISSIONS.items():
    _RBAC.grant(role_name, list(permissions))


async def get_current_user(authorization: str | None = Header(default=None, alias="Authorization")) -> AuthenticatedUser:
    token = extract_bearer_token(authorization)
    if token is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token")

    if await is_access_token_revoked(hash_token(token)):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token has been revoked")

    try:
        claims = decode_access_token(token)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token") from exc

    subject = str(claims.get("sub") or "")
    if not subject:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token subject")

    return AuthenticatedUser(
        subject=subject,
        user_id=claims.get("user_id"),
        username=claims.get("username"),
        role=claims.get("role"),
        claims=claims,
    )


def require_admin(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin role required")
    return user


def require_permission(permission: str):
    def dependency(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        role_name = (user.role or "").lower()
        if not role_name or not _RBAC.check(role_name, permission):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"Permission '{permission}' required")
        return user

    return dependency
