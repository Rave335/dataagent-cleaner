"""redis支持的共享内存黑板，用于代理协作."""

from __future__ import annotations

import json
import os
import time
import uuid
import asyncio
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import redis.asyncio as redis

from backend.common.logger import get_logger

logger = get_logger("knowledge.memory")


class MemoryBlackboard:
    def __init__(self, redis_url: str | None = None, default_ttl: int = 86400) -> None:
        self.redis_url = redis_url or os.getenv("REDIS_URL", "redis://localhost:6379/0")
        self.default_ttl = default_ttl
        self._client: redis.Redis | None = None

    async def client(self) -> redis.Redis:
        if self._client is None:
            self._client = redis.from_url(self.redis_url, decode_responses=True)
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def ping(self) -> bool:
        try:
            await (await self.client()).ping()
            return True
        except Exception as exc:
            logger.warning("Redis connectivity check failed: %s", exc)
            return False

    def _key(self, *parts: str) -> str:
        return "dataagent:" + ":".join(str(part).strip(":") for part in parts)

    async def set_json(self, namespace: str, key: str, value: Any, ttl: int | None = None) -> None:
        redis_client = await self.client()
        await redis_client.set(self._key(namespace, key), json.dumps(value, ensure_ascii=False), ex=ttl or self.default_ttl)

    async def get_json(self, namespace: str, key: str, default: Any = None) -> Any:
        redis_client = await self.client()
        value = await redis_client.get(self._key(namespace, key))
        if value is None:
            return default
        return json.loads(value)

    async def delete(self, namespace: str, key: str) -> int:
        redis_client = await self.client()
        return await redis_client.delete(self._key(namespace, key))

    async def append_event(self, task_id: str, event: dict[str, Any], max_events: int = 1000) -> None:
        redis_client = await self.client()
        key = self._key("task", task_id, "events")
        event_payload = {"ts": time.time(), **event}
        await redis_client.lpush(key, json.dumps(event_payload, ensure_ascii=False))
        await redis_client.ltrim(key, 0, max_events - 1)
        await redis_client.expire(key, self.default_ttl)

    async def list_events(self, task_id: str, limit: int = 100) -> list[dict[str, Any]]:
        redis_client = await self.client()
        values = await redis_client.lrange(self._key("task", task_id, "events"), 0, limit - 1)
        return [json.loads(value) for value in values]

    async def set_task_state(self, task_id: str, state: dict[str, Any], ttl: int | None = None) -> None:
        await self.set_json("task_state", task_id, state, ttl=ttl)

    async def get_task_state(self, task_id: str) -> dict[str, Any]:
        return await self.get_json("task_state", task_id, default={})

    @asynccontextmanager
    async def lock(self, name: str, ttl: int = 30, wait_timeout: float = 5.0) -> AsyncIterator[bool]:
        redis_client = await self.client()
        key = self._key("lock", name)
        token = str(uuid.uuid4())
        deadline = time.monotonic() + wait_timeout
        acquired = False

        while time.monotonic() < deadline:
            acquired = bool(await redis_client.set(key, token, nx=True, ex=ttl))
            if acquired:
                break
            await asyncio.sleep(0.1)

        try:
            yield acquired
        finally:
            if acquired:
                current = await redis_client.get(key)
                if current == token:
                    await redis_client.delete(key)
