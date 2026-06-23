"""Authentication routes."""

from __future__ import annotations

import os

from fastapi import APIRouter, Body, Depends, HTTPException, Header
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.auth import AuthenticatedUser, get_current_user
from backend.api.dependencies import (
    clear_login_failures,
    get_db_session,
    get_lockout_state,
    has_refresh_token,
    record_login_failure,
    revoke_access_token,
    revoke_refresh_token,
    store_refresh_token,
)
from backend.common.logger import get_logger
from backend.common.security import (
    build_auth_claims,
    create_access_token,
    create_refresh_token,
    decode_access_token,
    extract_bearer_token,
    get_token_expiry_seconds,
    hash_token,
    verify_password,
)
from backend.models.schemas import ApiResponse
from backend.models.service import ensure_default_admin, get_user_by_username, update_user_last_login

logger = get_logger("api.auth")
router = APIRouter(prefix="/auth", tags=["auth"])


class TokenRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=128)
    password: str = Field(..., min_length=1, max_length=256)
    role: str = "admin"


class RefreshTokenRequest(BaseModel):
    refresh_token: str = Field(..., min_length=1)


def _build_token_payload(username: str, role: str, user_id: str | None) -> dict[str, str | None]:
    return {
        **build_auth_claims(username, role=role),
        "user_id": user_id,
    }


async def _issue_token_pair(subject: str, username: str, role: str, user_id: str | None) -> dict[str, str | None]:
    claims = _build_token_payload(username=username, role=role, user_id=user_id)
    access_token = create_access_token(subject=subject, extra_claims=claims)
    refresh_token = create_refresh_token(subject=subject, extra_claims=claims)
    refresh_claims = decode_access_token(refresh_token)
    await store_refresh_token(hash_token(refresh_token), username, get_token_expiry_seconds(refresh_claims))
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "username": username,
        "role": role,
        "user_id": user_id,
    }


@router.post("/token", response_model=ApiResponse)
async def issue_token(
    payload: TokenRequest = Body(...),
    db: AsyncSession = Depends(get_db_session),
) -> ApiResponse:
    failures, ttl = await get_lockout_state(payload.username)
    if failures >= 5:
        raise HTTPException(status_code=429, detail=f"Account locked due to repeated failures. Retry in {ttl}s.")

    try:
        await ensure_default_admin(db)
        user = await get_user_by_username(db, payload.username)
        if user is not None and user.is_active and verify_password(payload.password, user.password_hash):
            role_name = user.role.name if user.role is not None else payload.role
            await update_user_last_login(db, user.id)
            await clear_login_failures(payload.username)
            return ApiResponse(
                data=await _issue_token_pair(
                    subject=str(user.id),
                    username=user.username,
                    role=role_name,
                    user_id=str(user.id),
                )
            )
    except Exception as exc:
        logger.warning("DB-backed auth unavailable, falling back to env credentials: %s", exc)

    expected_user = os.getenv("ADMIN_USERNAME", "admin")
    expected_password = os.getenv("ADMIN_PASSWORD", "admin123")
    if payload.username != expected_user or payload.password != expected_password:
        failures, ttl = await record_login_failure(payload.username)
        if failures >= 5:
            raise HTTPException(status_code=429, detail=f"Account locked due to repeated failures. Retry in {ttl}s.")
        raise HTTPException(status_code=401, detail="Invalid credentials")

    await clear_login_failures(payload.username)
    return ApiResponse(
        data=await _issue_token_pair(
            subject=payload.username,
            username=payload.username,
            role=payload.role,
            user_id=None,
        )
    )


@router.post("/refresh", response_model=ApiResponse)
async def refresh_token(payload: RefreshTokenRequest = Body(...)) -> ApiResponse:
    try:
        claims = decode_access_token(payload.refresh_token)
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token") from exc

    if claims.get("typ") != "refresh":
        raise HTTPException(status_code=401, detail="Invalid token type")

    token_hash = hash_token(payload.refresh_token)
    if not await has_refresh_token(token_hash):
        raise HTTPException(status_code=401, detail="Refresh token has been revoked or is unknown")

    await revoke_refresh_token(token_hash)
    return ApiResponse(
        data=await _issue_token_pair(
            subject=str(claims.get("sub") or ""),
            username=str(claims.get("username") or ""),
            role=str(claims.get("role") or "viewer"),
            user_id=claims.get("user_id"),
        )
    )


@router.post("/logout", response_model=ApiResponse)
async def logout(
    user: AuthenticatedUser = Depends(get_current_user),
    authorization: str | None = Header(default=None, alias="Authorization"),
    payload: RefreshTokenRequest | None = Body(default=None),
) -> ApiResponse:
    del user
    access_token = extract_bearer_token(authorization)
    if access_token:
        try:
            access_claims = decode_access_token(access_token)
            await revoke_access_token(hash_token(access_token), get_token_expiry_seconds(access_claims))
        except Exception as exc:
            logger.warning("Unable to revoke access token during logout: %s", exc)

    if payload and payload.refresh_token:
        await revoke_refresh_token(hash_token(payload.refresh_token))

    return ApiResponse(data={"logged_out": True})
