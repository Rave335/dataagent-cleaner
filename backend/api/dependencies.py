"""FastAPI dependency providers."""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator
import time

import redis.asyncio as redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from backend.common.logger import get_logger
from backend.common.settings import get_settings

logger = get_logger("api.dependencies")
settings = get_settings()

engine = create_async_engine(settings.database_url, pool_size=20, max_overflow=10, pool_pre_ping=True)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)

_redis_client: redis.Redis | None = None
_local_refresh_tokens: dict[str, tuple[str, float]] = {}
_local_revoked_access_tokens: dict[str, float] = {}


def _purge_expired_local_tokens() -> None:
    now = time.time()
    expired_refresh = [key for key, (_, expires_at) in _local_refresh_tokens.items() if expires_at <= now]
    for key in expired_refresh:
        _local_refresh_tokens.pop(key, None)

    expired_access = [key for key, expires_at in _local_revoked_access_tokens.items() if expires_at <= now]
    for key in expired_access:
        _local_revoked_access_tokens.pop(key, None)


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


async def increment_rate_limit(bucket: str, limit: int, window_seconds: int) -> tuple[int, int]:
    try:
        redis_client = await get_redis_client()
        current = await redis_client.incr(bucket)
        if current == 1:
            await redis_client.expire(bucket, window_seconds)
        ttl = await redis_client.ttl(bucket)
        return int(current), int(ttl if ttl is not None and ttl >= 0 else window_seconds)
    except Exception as exc:
        logger.warning("Rate limit backend unavailable for bucket %s: %s", bucket, exc)
        return 0, window_seconds


async def get_lockout_state(username: str) -> tuple[int, int]:
    try:
        redis_client = await get_redis_client()
        key = f"dataagent:auth:failures:{username}"
        current = await redis_client.get(key)
        ttl = await redis_client.ttl(key)
        return int(current or 0), int(ttl if ttl is not None and ttl >= 0 else 0)
    except Exception as exc:
        logger.warning("Lockout backend unavailable for %s: %s", username, exc)
        return 0, 0


async def record_login_failure(username: str, max_attempts: int = 5, lock_seconds: int = 900) -> tuple[int, int]:
    try:
        redis_client = await get_redis_client()
        key = f"dataagent:auth:failures:{username}"
        current = await redis_client.incr(key)
        if current == 1:
            await redis_client.expire(key, lock_seconds)
        ttl = await redis_client.ttl(key)
        return int(current), int(ttl if ttl is not None and ttl >= 0 else lock_seconds)
    except Exception as exc:
        logger.warning("Login failure backend unavailable for %s: %s", username, exc)
        return 0, lock_seconds


async def clear_login_failures(username: str) -> None:
    try:
        redis_client = await get_redis_client()
        await redis_client.delete(f"dataagent:auth:failures:{username}")
    except Exception as exc:
        logger.warning("Failed to clear login failures for %s: %s", username, exc)


async def store_refresh_token(token_hash: str, username: str, ttl_seconds: int) -> None:
    _purge_expired_local_tokens()
    _local_refresh_tokens[token_hash] = (username, time.time() + ttl_seconds)
    try:
        redis_client = await get_redis_client()
        await redis_client.setex(f"dataagent:auth:refresh:{token_hash}", ttl_seconds, username)
    except Exception as exc:
        logger.warning("Failed to store refresh token for %s: %s", username, exc)


async def has_refresh_token(token_hash: str) -> bool:
    _purge_expired_local_tokens()
    try:
        redis_client = await get_redis_client()
        return bool(await redis_client.exists(f"dataagent:auth:refresh:{token_hash}"))
    except Exception as exc:
        logger.warning("Refresh token backend unavailable for %s: %s", token_hash, exc)
        return token_hash in _local_refresh_tokens


async def revoke_refresh_token(token_hash: str) -> None:
    _local_refresh_tokens.pop(token_hash, None)
    try:
        redis_client = await get_redis_client()
        await redis_client.delete(f"dataagent:auth:refresh:{token_hash}")
    except Exception as exc:
        logger.warning("Failed to revoke refresh token %s: %s", token_hash, exc)


async def revoke_access_token(token_hash: str, ttl_seconds: int) -> None:
    _purge_expired_local_tokens()
    _local_revoked_access_tokens[token_hash] = time.time() + ttl_seconds
    try:
        redis_client = await get_redis_client()
        await redis_client.setex(f"dataagent:auth:revoked:{token_hash}", ttl_seconds, "1")
    except Exception as exc:
        logger.warning("Failed to revoke access token %s: %s", token_hash, exc)


async def is_access_token_revoked(token_hash: str) -> bool:
    _purge_expired_local_tokens()
    try:
        redis_client = await get_redis_client()
        return bool(await redis_client.exists(f"dataagent:auth:revoked:{token_hash}"))
    except Exception as exc:
        logger.warning("Access token revocation backend unavailable for %s: %s", token_hash, exc)
        return token_hash in _local_revoked_access_tokens


async def close_resources() -> None:
    global _redis_client
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None
    await engine.dispose()
    logger.info("API resources closed.")
