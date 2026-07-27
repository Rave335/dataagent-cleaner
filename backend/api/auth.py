"""JWT auth helpers for FastAPI dependencies."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import uuid

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.dependencies import get_db_session, is_access_token_revoked, is_auth_session_active
from backend.common.permissions import get_default_permissions, normalize_role_name
from backend.common.security import decode_access_token, extract_bearer_token, hash_token
from backend.models.service import get_role_permissions


@dataclass(frozen=True)
class AuthenticatedUser:
    subject: str
    user_id: str | None = None
    username: str | None = None
    role: str | None = None
    claims: dict[str, Any] | None = None


async def get_current_user(authorization: str | None = Header(default=None, alias="Authorization")) -> AuthenticatedUser:
    token = extract_bearer_token(authorization)
    if token is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="缺少登录令牌")

    if await is_access_token_revoked(hash_token(token)):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="登录令牌已失效")

    try:
        claims = decode_access_token(token)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="登录令牌无效或已过期") from exc

    session_id = str(claims.get("session_id") or "")
    if session_id and not await is_auth_session_active(session_id):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="登录会话已过期或已失效")

    subject = str(claims.get("sub") or "")
    if not subject:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="登录令牌主体无效")

    return AuthenticatedUser(
        subject=subject,
        user_id=claims.get("user_id"),
        username=claims.get("username"),
        role=claims.get("role"),
        claims=claims,
    )


def get_authenticated_user_id(user: AuthenticatedUser) -> uuid.UUID:
    """Return the stable account identifier required for owned resources."""
    raw_user_id = user.user_id or user.subject
    try:
        return uuid.UUID(str(raw_user_id))
    except (TypeError, ValueError, AttributeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="登录令牌缺少有效的用户标识",
        ) from exc


def require_admin(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="需要管理员权限")
    return user


def require_permission(permission: str):
    async def dependency(
        user: AuthenticatedUser = Depends(get_current_user),
        db: AsyncSession = Depends(get_db_session),
    ) -> AuthenticatedUser:
        role_name = (user.role or "").lower()
        if not role_name:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"缺少权限：{permission}")
        try:
            permissions = await get_role_permissions(db, role_name=normalize_role_name(role_name))
        except Exception:
            await db.rollback()
            permissions = get_default_permissions(role_name)
        if not permissions:
            permissions = get_default_permissions(role_name)
        if permission not in permissions:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"缺少权限：{permission}")
        return user

    return dependency
