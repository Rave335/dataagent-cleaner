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
    get_auth_session,
    get_db_session,
    get_lockout_state,
    has_refresh_token,
    is_auth_session_active,
    list_auth_sessions,
    record_login_failure,
    revoke_access_token,
    revoke_auth_session,
    revoke_refresh_token,
    store_auth_session,
    store_refresh_token,
)
from backend.common.local_auth_store import (
    ensure_default_local_admin,
    get_local_user_by_username,
    update_local_user_last_login,
    update_local_user_password,
    upsert_local_user,
)
from backend.common.logger import get_logger
from backend.common.security import (
    build_auth_claims,
    create_access_token,
    create_refresh_token,
    decode_access_token,
    extract_bearer_token,
    get_token_expiry_seconds,
    hash_password,
    hash_token,
    verify_password,
)
from backend.models.schemas import ApiResponse
from backend.models.service import ensure_default_admin, get_user_by_username, update_user_last_login, update_user_password

logger = get_logger("api.auth")
router = APIRouter(prefix="/auth", tags=["auth"])


class TokenRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=128)
    password: str = Field(..., min_length=1, max_length=256)
    role: str = "admin"


class RefreshTokenRequest(BaseModel):
    refresh_token: str = Field(..., min_length=1)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=256)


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


async def _raise_invalid_credentials(username: str) -> None:
    failures, ttl = await record_login_failure(username)
    if failures >= 5:
        raise HTTPException(status_code=429, detail=f"账户因连续登录失败已被锁定，请在 {ttl} 秒后重试")
    raise HTTPException(status_code=401, detail="用户名或密码错误")


async def _revoke_other_user_sessions(username: str, current_session_id: str | None) -> int:
    resolved_current_session_id = str(current_session_id or "")
    if not resolved_current_session_id:
        return 0

    revoked_count = 0
    for snapshot in await list_auth_sessions(username):
        session_id = str(snapshot.get("session_id") or "")
        if not session_id or session_id == resolved_current_session_id:
            continue

        refresh_token_hash = str(snapshot.get("refresh_token_hash") or "")
        if refresh_token_hash:
            await revoke_refresh_token(refresh_token_hash)
        await revoke_auth_session(session_id)
        revoked_count += 1

    return revoked_count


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
        db_user = await get_user_by_username(db, payload.username)
    except Exception as exc:
        db_user = None
        logger.warning("DB-backed auth unavailable, falling back to local/env credentials: %s", exc)

    if db_user is not None:
        if not db_user.is_active or not verify_password(payload.password, db_user.password_hash):
            await _raise_invalid_credentials(payload.username)

        role_name = db_user.role.name if db_user.role is not None else payload.role
        await update_user_last_login(db, db_user.id)
        await clear_login_failures(payload.username)
        return ApiResponse(
            data=await _issue_token_pair(
                subject=str(db_user.id),
                username=db_user.username,
                role=role_name,
                user_id=str(db_user.id),
                client_ip=request.client.host if request.client else None,
                user_agent=request.headers.get("User-Agent"),
            )
        )

    try:
        await ensure_default_local_admin()
        local_user = await get_local_user_by_username(payload.username)
    except Exception as exc:
        local_user = None
        logger.warning("Local auth store unavailable, falling back to env credentials: %s", exc)

    if local_user is not None:
        if not local_user.is_active or not verify_password(payload.password, local_user.password_hash):
            await _raise_invalid_credentials(payload.username)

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
    if payload.username == expected_user and payload.password == expected_password:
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

    await _raise_invalid_credentials(payload.username)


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


@router.post("/change-password", response_model=ApiResponse)
async def change_password(
    payload: PasswordChangeRequest = Body(...),
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> ApiResponse:
    try:
        await ensure_auth_state_backend_ready()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    username = str(user.username or "").strip()
    if not username:
        raise HTTPException(status_code=400, detail="令牌中缺少用户名")
    if payload.current_password == payload.new_password:
        raise HTTPException(status_code=400, detail="新密码不能与当前密码相同")

    current_session_id = str((user.claims or {}).get("session_id") or "")
    password_hash = hash_password(payload.new_password)

    try:
        db_user = await get_user_by_username(db, username)
    except Exception as exc:
        db_user = None
        logger.warning("DB-backed password change unavailable, falling back to local auth store: %s", exc)

    if db_user is not None and db_user.is_active and verify_password(payload.current_password, db_user.password_hash):
        updated_user = await update_user_password(db, user_id=db_user.id, password_hash=password_hash)
        if updated_user is None:
            raise HTTPException(status_code=404, detail="用户不存在")

        revoked_count = await _revoke_other_user_sessions(username, current_session_id)
        return ApiResponse(
            data={
                "username": updated_user.username,
                "updated_at": updated_user.updated_at.isoformat(),
                "other_sessions_revoked": revoked_count,
                "source": "database",
            }
        )

    if db_user is not None and not db_user.is_active:
        raise HTTPException(status_code=403, detail="当前账号已停用")

    try:
        await ensure_default_local_admin()
        local_user = await get_local_user_by_username(username)
    except Exception as exc:
        local_user = None
        logger.warning("Local auth store unavailable during password change: %s", exc)

    if local_user is not None:
        if not local_user.is_active:
            raise HTTPException(status_code=403, detail="当前账号已停用")
        if not verify_password(payload.current_password, local_user.password_hash):
            raise HTTPException(status_code=400, detail="当前密码错误")

        updated_user = await update_local_user_password(local_user.id, password_hash)
        if updated_user is None:
            raise HTTPException(status_code=404, detail="用户不存在")

        revoked_count = await _revoke_other_user_sessions(username, current_session_id)
        return ApiResponse(
            data={
                "username": updated_user.username,
                "updated_at": updated_user.updated_at.isoformat(),
                "other_sessions_revoked": revoked_count,
                "source": "local",
            }
        )

    expected_user = os.getenv("ADMIN_USERNAME", "admin")
    expected_password = os.getenv("ADMIN_PASSWORD", "admin123")
    if username == expected_user and payload.current_password == expected_password:
        try:
            updated_user = await upsert_local_user(
                username=expected_user,
                password_hash=password_hash,
                role_name="admin",
                display_name="Administrator",
                is_active=True,
            )
        except Exception as exc:
            logger.warning("Unable to persist fallback admin password: %s", exc)
            raise HTTPException(status_code=503, detail="当前账号暂不支持在线修改密码") from exc

        revoked_count = await _revoke_other_user_sessions(username, current_session_id)
        return ApiResponse(
            data={
                "username": updated_user.username,
                "updated_at": updated_user.updated_at.isoformat(),
                "other_sessions_revoked": revoked_count,
                "source": "local-bootstrap",
            }
        )

    raise HTTPException(status_code=400, detail="当前密码错误")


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
