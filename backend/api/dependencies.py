"""FastAPI dependency providers."""

from __future__ import annotations

import json
import os
from collections.abc import AsyncGenerator
from datetime import datetime, timedelta, timezone
import time
from typing import Any

import redis.asyncio as redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from backend.common.logger import get_logger
from backend.common.settings import get_settings

logger = get_logger("api.dependencies")
settings = get_settings()

_db_connect_timeout = max(float(os.getenv("DATABASE_CONNECT_TIMEOUT_SECONDS", "0.5")), 0.05)
engine = create_async_engine(
    settings.database_url,
    pool_size=20,
    max_overflow=10,
    pool_pre_ping=True,
    connect_args={"timeout": _db_connect_timeout},
)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)

_redis_client: redis.Redis | None = None
_redis_unavailable_until = 0.0
_redis_backoff_seconds = max(int(os.getenv("REDIS_RECOVERY_RETRY_SECONDS", "60")), 1)
_db_unavailable_until = 0.0
_db_backoff_seconds = max(int(os.getenv("DATABASE_RECOVERY_RETRY_SECONDS", "60")), 1)
_local_refresh_tokens: dict[str, tuple[str, float]] = {}
_local_revoked_access_tokens: dict[str, float] = {}
_local_auth_sessions: dict[str, dict[str, Any]] = {}
_local_user_session_index: dict[str, set[str]] = {}


def _app_env() -> str:
    return os.getenv("APP_ENV", "development").strip().lower()


def auth_state_backend_required() -> bool:
    raw_value = os.getenv("AUTH_REQUIRE_REDIS")
    if raw_value is not None:
        return raw_value.strip().lower() == "true"
    return _app_env() not in {"development", "dev", "local", "test"}


def _purge_expired_local_tokens() -> None:
    now = time.time()
    expired_refresh = [key for key, (_, expires_at) in _local_refresh_tokens.items() if expires_at <= now]
    for key in expired_refresh:
        _local_refresh_tokens.pop(key, None)

    expired_access = [key for key, expires_at in _local_revoked_access_tokens.items() if expires_at <= now]
    for key in expired_access:
        _local_revoked_access_tokens.pop(key, None)

    expired_sessions = [session_id for session_id, snapshot in _local_auth_sessions.items() if _session_is_expired(snapshot)]
    for session_id in expired_sessions:
        _remove_local_auth_session(session_id)


def _session_storage_key(session_id: str) -> str:
    return f"dataagent:auth:session:{session_id}"


def _user_session_index_key(username: str) -> str:
    return f"dataagent:auth:user_sessions:{username}"


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _session_is_expired(snapshot: dict[str, Any]) -> bool:
    expires_at = _parse_datetime(str(snapshot.get("expires_at") or ""))
    if expires_at is None:
        return True
    return expires_at.timestamp() <= time.time()


def _store_local_auth_session(snapshot: dict[str, Any]) -> None:
    session_id = str(snapshot.get("session_id") or "")
    username = str(snapshot.get("username") or "")
    if not session_id or not username:
        return
    _local_auth_sessions[session_id] = snapshot
    _local_user_session_index.setdefault(username, set()).add(session_id)


def _remove_local_auth_session(session_id: str) -> None:
    snapshot = _local_auth_sessions.pop(session_id, None)
    if snapshot is None:
        return
    username = str(snapshot.get("username") or "")
    if not username:
        return
    session_ids = _local_user_session_index.get(username)
    if session_ids is None:
        return
    session_ids.discard(session_id)
    if not session_ids:
        _local_user_session_index.pop(username, None)


def _build_auth_session_snapshot(
    *,
    session_id: str,
    username: str,
    role: str,
    user_id: str | None,
    refresh_token_hash: str,
    ttl_seconds: int,
    client_ip: str | None = None,
    user_agent: str | None = None,
    created_at: str | None = None,
) -> dict[str, Any]:
    now = _now_utc()
    created_at_value = _parse_datetime(created_at) or now
    expires_at = now + timedelta(seconds=max(ttl_seconds, 1))
    return {
        "session_id": session_id,
        "username": username,
        "role": role,
        "user_id": user_id,
        "refresh_token_hash": refresh_token_hash,
        "client_ip": client_ip,
        "user_agent": user_agent,
        "created_at": created_at_value.isoformat(),
        "updated_at": now.isoformat(),
        "expires_at": expires_at.isoformat(),
    }


def is_redis_temporarily_unavailable() -> bool:
    return time.time() < _redis_unavailable_until


def _mark_redis_unavailable(exc: Exception, message: str) -> None:
    global _redis_client, _redis_unavailable_until
    _redis_client = None
    _redis_unavailable_until = time.time() + _redis_backoff_seconds
    logger.warning("%s: %s", message, exc)


def is_db_temporarily_unavailable() -> bool:
    return time.time() < _db_unavailable_until


def mark_db_unavailable(exc: Exception, message: str) -> None:
    global _db_unavailable_until
    _db_unavailable_until = time.time() + _db_backoff_seconds
    logger.warning("%s: %s", message, exc)


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


async def get_redis_client() -> redis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.from_url(
            settings.redis_url,
            decode_responses=True,
            socket_connect_timeout=float(os.getenv("REDIS_SOCKET_CONNECT_TIMEOUT", "0.5")),
            socket_timeout=float(os.getenv("REDIS_SOCKET_TIMEOUT", "0.5")),
            retry_on_timeout=False,
        )
    return _redis_client


async def ensure_auth_state_backend_ready() -> None:
    if not auth_state_backend_required():
        return
    if is_redis_temporarily_unavailable():
        raise RuntimeError("当前环境要求 Redis 支持登录、令牌刷新和退出，请先确认 Redis 服务可用")
    try:
        redis_client = await get_redis_client()
        await redis_client.ping()
    except Exception as exc:
        _mark_redis_unavailable(exc, "Auth state backend unavailable")
        raise RuntimeError("当前环境要求 Redis 支持登录、令牌刷新和退出，请先确认 Redis 服务可用") from exc


async def store_auth_session(
    *,
    session_id: str,
    username: str,
    role: str,
    user_id: str | None,
    refresh_token_hash: str,
    ttl_seconds: int,
    client_ip: str | None = None,
    user_agent: str | None = None,
    created_at: str | None = None,
) -> dict[str, Any]:
    _purge_expired_local_tokens()
    snapshot = _build_auth_session_snapshot(
        session_id=session_id,
        username=username,
        role=role,
        user_id=user_id,
        refresh_token_hash=refresh_token_hash,
        ttl_seconds=ttl_seconds,
        client_ip=client_ip,
        user_agent=user_agent,
        created_at=created_at,
    )
    _store_local_auth_session(snapshot)
    if is_redis_temporarily_unavailable():
        return snapshot
    try:
        redis_client = await get_redis_client()
        await redis_client.setex(_session_storage_key(session_id), ttl_seconds, json.dumps(snapshot, ensure_ascii=False))
        await redis_client.sadd(_user_session_index_key(username), session_id)
        await redis_client.expire(_user_session_index_key(username), ttl_seconds)
    except Exception as exc:
        _mark_redis_unavailable(exc, f"Failed to store auth session {session_id} for {username}")
    return snapshot


async def get_auth_session(session_id: str) -> dict[str, Any] | None:
    _purge_expired_local_tokens()
    if is_redis_temporarily_unavailable():
        return _local_auth_sessions.get(session_id)
    try:
        redis_client = await get_redis_client()
        payload = await redis_client.get(_session_storage_key(session_id))
        if not payload:
            return _local_auth_sessions.get(session_id)
        snapshot = json.loads(payload)
        if isinstance(snapshot, dict):
            _store_local_auth_session(snapshot)
            return snapshot
    except Exception as exc:
        _mark_redis_unavailable(exc, f"Auth session backend unavailable for {session_id}")
    return _local_auth_sessions.get(session_id)


async def list_auth_sessions(username: str) -> list[dict[str, Any]]:
    _purge_expired_local_tokens()
    if is_redis_temporarily_unavailable():
        session_ids = _local_user_session_index.get(username, set())
        snapshots = [_local_auth_sessions[session_id] for session_id in session_ids if session_id in _local_auth_sessions]
    else:
        snapshots: list[dict[str, Any]] = []
        try:
            redis_client = await get_redis_client()
            session_ids = await redis_client.smembers(_user_session_index_key(username))
            for session_id in session_ids:
                payload = await redis_client.get(_session_storage_key(session_id))
                if not payload:
                    await redis_client.srem(_user_session_index_key(username), session_id)
                    continue
                snapshot = json.loads(payload)
                if isinstance(snapshot, dict):
                    _store_local_auth_session(snapshot)
                    snapshots.append(snapshot)
        except Exception as exc:
            _mark_redis_unavailable(exc, f"Failed to list auth sessions for {username}")
            session_ids = _local_user_session_index.get(username, set())
            snapshots = [_local_auth_sessions[session_id] for session_id in session_ids if session_id in _local_auth_sessions]
    return sorted(snapshots, key=lambda item: item.get("updated_at") or "", reverse=True)


async def revoke_auth_session(session_id: str) -> None:
    snapshot = await get_auth_session(session_id)
    _remove_local_auth_session(session_id)
    if is_redis_temporarily_unavailable():
        return
    try:
        redis_client = await get_redis_client()
        await redis_client.delete(_session_storage_key(session_id))
        username = str(snapshot.get("username") or "") if snapshot else ""
        if username:
            await redis_client.srem(_user_session_index_key(username), session_id)
    except Exception as exc:
        _mark_redis_unavailable(exc, f"Failed to revoke auth session {session_id}")


async def is_auth_session_active(session_id: str) -> bool:
    snapshot = await get_auth_session(session_id)
    return snapshot is not None and not _session_is_expired(snapshot)


async def increment_rate_limit(bucket: str, limit: int, window_seconds: int) -> tuple[int, int]:
    if is_redis_temporarily_unavailable():
        return 0, window_seconds
    try:
        redis_client = await get_redis_client()
        current = await redis_client.incr(bucket)
        if current == 1:
            await redis_client.expire(bucket, window_seconds)
        ttl = await redis_client.ttl(bucket)
        return int(current), int(ttl if ttl is not None and ttl >= 0 else window_seconds)
    except Exception as exc:
        _mark_redis_unavailable(exc, f"Rate limit backend unavailable for bucket {bucket}")
        return 0, window_seconds


async def get_lockout_state(username: str) -> tuple[int, int]:
    if is_redis_temporarily_unavailable():
        return 0, 0
    try:
        redis_client = await get_redis_client()
        key = f"dataagent:auth:failures:{username}"
        current = await redis_client.get(key)
        ttl = await redis_client.ttl(key)
        return int(current or 0), int(ttl if ttl is not None and ttl >= 0 else 0)
    except Exception as exc:
        _mark_redis_unavailable(exc, f"Lockout backend unavailable for {username}")
        return 0, 0


async def record_login_failure(username: str, max_attempts: int = 5, lock_seconds: int = 900) -> tuple[int, int]:
    if is_redis_temporarily_unavailable():
        return 0, lock_seconds
    try:
        redis_client = await get_redis_client()
        key = f"dataagent:auth:failures:{username}"
        current = await redis_client.incr(key)
        if current == 1:
            await redis_client.expire(key, lock_seconds)
        ttl = await redis_client.ttl(key)
        return int(current), int(ttl if ttl is not None and ttl >= 0 else lock_seconds)
    except Exception as exc:
        _mark_redis_unavailable(exc, f"Login failure backend unavailable for {username}")
        return 0, lock_seconds


async def clear_login_failures(username: str) -> None:
    if is_redis_temporarily_unavailable():
        return
    try:
        redis_client = await get_redis_client()
        await redis_client.delete(f"dataagent:auth:failures:{username}")
    except Exception as exc:
        _mark_redis_unavailable(exc, f"Failed to clear login failures for {username}")


async def store_refresh_token(token_hash: str, username: str, ttl_seconds: int) -> None:
    _purge_expired_local_tokens()
    _local_refresh_tokens[token_hash] = (username, time.time() + ttl_seconds)
    if is_redis_temporarily_unavailable():
        return
    try:
        redis_client = await get_redis_client()
        await redis_client.setex(f"dataagent:auth:refresh:{token_hash}", ttl_seconds, username)
    except Exception as exc:
        _mark_redis_unavailable(exc, f"Failed to store refresh token for {username}")


async def has_refresh_token(token_hash: str) -> bool:
    _purge_expired_local_tokens()
    if is_redis_temporarily_unavailable():
        return token_hash in _local_refresh_tokens
    try:
        redis_client = await get_redis_client()
        return bool(await redis_client.exists(f"dataagent:auth:refresh:{token_hash}"))
    except Exception as exc:
        _mark_redis_unavailable(exc, f"Refresh token backend unavailable for {token_hash}")
        return token_hash in _local_refresh_tokens


async def revoke_refresh_token(token_hash: str) -> None:
    _local_refresh_tokens.pop(token_hash, None)
    if is_redis_temporarily_unavailable():
        return
    try:
        redis_client = await get_redis_client()
        await redis_client.delete(f"dataagent:auth:refresh:{token_hash}")
    except Exception as exc:
        _mark_redis_unavailable(exc, f"Failed to revoke refresh token {token_hash}")


async def revoke_access_token(token_hash: str, ttl_seconds: int) -> None:
    _purge_expired_local_tokens()
    _local_revoked_access_tokens[token_hash] = time.time() + ttl_seconds
    if is_redis_temporarily_unavailable():
        return
    try:
        redis_client = await get_redis_client()
        await redis_client.setex(f"dataagent:auth:revoked:{token_hash}", ttl_seconds, "1")
    except Exception as exc:
        _mark_redis_unavailable(exc, f"Failed to revoke access token {token_hash}")


async def is_access_token_revoked(token_hash: str) -> bool:
    _purge_expired_local_tokens()
    if is_redis_temporarily_unavailable():
        return token_hash in _local_revoked_access_tokens
    try:
        redis_client = await get_redis_client()
        return bool(await redis_client.exists(f"dataagent:auth:revoked:{token_hash}"))
    except Exception as exc:
        _mark_redis_unavailable(exc, f"Access token revocation backend unavailable for {token_hash}")
        return token_hash in _local_revoked_access_tokens


async def close_resources() -> None:
    global _redis_client
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None
    await engine.dispose()
    logger.info("API resources closed.")
