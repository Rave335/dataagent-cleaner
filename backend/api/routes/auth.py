"""Authentication routes."""

from __future__ import annotations

import os

from fastapi import APIRouter, Body, Depends, HTTPException, Header, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.auth import AuthenticatedUser, get_current_user
from backend.api.dependencies import (
    clear_login_failures,
    ensure_auth_state_backend_ready,
    get_db_session,
    get_lockout_state,
    get_auth_session,
    has_refresh_token,
    is_auth_session_active,
    list_auth_sessions,
    record_login_failure,
    revoke_access_token,
    revoke_auth_session,
    revoke_refresh_token,
    store_refresh_token,
    store_auth_session,
)
from backend.common.logger import get_logger
from backend.common.local_auth_store import ensure_default_local_admin, get_local_user_by_username, update_local_user_last_login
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


def _build_token_payload(username: str, role: str, user_id: str | None, session_id: str | None = None) -> dict[str, str | None]:
    return {
        **build_auth_claims(username, role=role),
        "user_id": user_id,
        "session_id": session_id,
    }


async def _issue_token_pair(
    subject: str,
    username: str,
    role: str,
    user_id: str | None,
    *,
    session_id: str | None = None,
    client_ip: str | None = None,
    user_agent: str | None = None,
) -> dict[str, str | None]:
    resolved_session_id = session_id or os.urandom(16).hex()
    claims = _build_token_payload(username=username, role=role, user_id=user_id, session_id=resolved_session_id)
    access_token = create_access_token(subject=subject, extra_claims=claims)
    refresh_token = create_refresh_token(subject=subject, extra_claims=claims)
    refresh_claims = decode_access_token(refresh_token)
    await store_refresh_token(hash_token(refresh_token), username, get_token_expiry_seconds(refresh_claims))
    await store_auth_session(
        session_id=resolved_session_id,
        username=username,
        role=role,
        user_id=user_id,
        refresh_token_hash=hash_token(refresh_token),
        ttl_seconds=get_token_expiry_seconds(refresh_claims),
        client_ip=client_ip,
        user_agent=user_agent,
    )
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "username": username,
        "role": role,
        "user_id": user_id,
        "session_id": resolved_session_id,
    }


@router.post("/token", response_model=ApiResponse)
async def issue_token(
    request: Request,
    payload: TokenRequest = Body(...),
    db: AsyncSession = Depends(get_db_session),
) -> ApiResponse:
    try:
        await ensure_auth_state_backend_ready()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    failures, ttl = await get_lockout_state(payload.username)
    if failures >= 5:
        raise HTTPException(status_code=429, detail=f"账户因连续登录失败已被锁定，请在 {ttl} 秒后重试")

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
                    client_ip=request.client.host if request.client else None,
                    user_agent=request.headers.get("User-Agent"),
                )
            )
    except Exception as exc:
        logger.warning("DB-backed auth unavailable, falling back to env credentials: %s", exc)

    await ensure_default_local_admin()
    local_user = await get_local_user_by_username(payload.username)
    if local_user is not None and local_user.is_active and verify_password(payload.password, local_user.password_hash):
        await update_local_user_last_login(local_user.id)
        await clear_login_failures(payload.username)
        return ApiResponse(
            data=await _issue_token_pair(
                subject=str(local_user.id),
                username=local_user.username,
                role=local_user.role,
                user_id=str(local_user.id),
                client_ip=request.client.host if request.client else None,
                user_agent=request.headers.get("User-Agent"),
            )
        )

    expected_user = os.getenv("ADMIN_USERNAME", "admin")
    expected_password = os.getenv("ADMIN_PASSWORD", "admin123")
    if payload.username != expected_user or payload.password != expected_password:
        failures, ttl = await record_login_failure(payload.username)
        if failures >= 5:
            raise HTTPException(status_code=429, detail=f"账户因连续登录失败已被锁定，请在 {ttl} 秒后重试")
        raise HTTPException(status_code=401, detail="用户名或密码错误")

    await clear_login_failures(payload.username)
    return ApiResponse(
        data=await _issue_token_pair(
            subject=payload.username,
            username=payload.username,
            role=payload.role,
            user_id=None,
            client_ip=request.client.host if request.client else None,
            user_agent=request.headers.get("User-Agent"),
        )
    )


@router.post("/refresh", response_model=ApiResponse)
async def refresh_token(payload: RefreshTokenRequest = Body(...)) -> ApiResponse:
    try:
        await ensure_auth_state_backend_ready()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    try:
        claims = decode_access_token(payload.refresh_token)
    except Exception as exc:
        raise HTTPException(status_code=401, detail="刷新令牌无效或已过期") from exc

    if claims.get("typ") != "refresh":
        raise HTTPException(status_code=401, detail="令牌类型无效")

    token_hash = hash_token(payload.refresh_token)
    if not await has_refresh_token(token_hash):
        raise HTTPException(status_code=401, detail="刷新令牌已失效或不存在")

    session_id = str(claims.get("session_id") or "")
    if not session_id or not await is_auth_session_active(session_id):
        raise HTTPException(status_code=401, detail="登录会话已过期或已失效")
    session_snapshot = await get_auth_session(session_id)
    if session_snapshot is None:
        raise HTTPException(status_code=401, detail="登录会话已过期或已失效")

    await revoke_refresh_token(token_hash)
    await revoke_auth_session(session_id)
    return ApiResponse(
        data=await _issue_token_pair(
            subject=str(claims.get("sub") or ""),
            username=str(claims.get("username") or ""),
            role=str(claims.get("role") or "viewer"),
            user_id=claims.get("user_id"),
            session_id=session_id,
            client_ip=str(session_snapshot.get("client_ip") or "") or None,
            user_agent=str(session_snapshot.get("user_agent") or "") or None,
        )
    )


@router.post("/logout", response_model=ApiResponse)
async def logout(
    user: AuthenticatedUser = Depends(get_current_user),
    authorization: str | None = Header(default=None, alias="Authorization"),
    payload: RefreshTokenRequest | None = Body(default=None),
) -> ApiResponse:
    del user
    try:
        await ensure_auth_state_backend_ready()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    access_token = extract_bearer_token(authorization)
    if access_token:
        try:
            access_claims = decode_access_token(access_token)
            await revoke_access_token(hash_token(access_token), get_token_expiry_seconds(access_claims))
        except Exception as exc:
            logger.warning("Unable to revoke access token during logout: %s", exc)

    if payload and payload.refresh_token:
        try:
            refresh_claims = decode_access_token(payload.refresh_token)
        except Exception:
            refresh_claims = {}
        session_id = str(refresh_claims.get("session_id") or "")
        await revoke_refresh_token(hash_token(payload.refresh_token))
        if session_id:
            await revoke_auth_session(session_id)

    return ApiResponse(data={"logged_out": True})


@router.get("/sessions", response_model=ApiResponse)
async def list_sessions(user: AuthenticatedUser = Depends(get_current_user)) -> ApiResponse:
    try:
        await ensure_auth_state_backend_ready()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    if not user.username:
        raise HTTPException(status_code=400, detail="令牌中缺少用户名")

    current_session_id = str((user.claims or {}).get("session_id") or "")
    sessions = await list_auth_sessions(user.username)
    items = [
        {
            "session_id": str(item.get("session_id") or ""),
            "username": str(item.get("username") or user.username),
            "role": str(item.get("role") or user.role or "viewer"),
            "user_id": item.get("user_id"),
            "client_ip": item.get("client_ip"),
            "user_agent": item.get("user_agent"),
            "created_at": item.get("created_at"),
            "updated_at": item.get("updated_at"),
            "expires_at": item.get("expires_at"),
            "current": str(item.get("session_id") or "") == current_session_id,
        }
        for item in sessions
    ]
    return ApiResponse(data={"items": items})


@router.delete("/sessions/{session_id}", response_model=ApiResponse)
async def revoke_session(
    session_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
) -> ApiResponse:
    try:
        await ensure_auth_state_backend_ready()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    snapshot = await get_auth_session(session_id)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="会话不存在")

    snapshot_username = str(snapshot.get("username") or "")
    if user.role != "admin" and snapshot_username != (user.username or ""):
        raise HTTPException(status_code=403, detail="不能撤销其他用户的会话")

    await revoke_auth_session(session_id)
    return ApiResponse(data={"revoked": True, "session_id": session_id})
