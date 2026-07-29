"""Health check and metrics endpoints."""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import Callable
from urllib.parse import urlparse
from urllib.request import urlopen

from fastapi import APIRouter, Depends, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.dependencies import get_db_session, get_redis_client
from backend.api.dependencies import is_db_temporarily_unavailable, mark_db_unavailable
from backend.common.status_labels import with_status_label
from backend.knowledge.graph_store import GraphStore
from backend.knowledge.vector_store import VectorStore
from backend.models.schemas import ApiResponse, HealthCheck

router = APIRouter(tags=["health"])

REQUEST_COUNTER = Counter("dataagent_http_requests_total", "Total HTTP requests handled by DataAgent.")
HEALTHCHECK_COUNTER = Counter("dataagent_healthcheck_total", "Health check endpoint calls.")
HEALTHCHECK_DURATION = Histogram("dataagent_healthcheck_duration_seconds", "Health check latency.")
DEPENDENCY_CHECK_TIMEOUT_SECONDS = max(float(os.getenv("HEALTH_DEPENDENCY_TIMEOUT_SECONDS", "3.0")), 0.1)
DEPENDENCY_CHECK_CACHE_SECONDS = max(float(os.getenv("HEALTH_DEPENDENCY_CACHE_SECONDS", "30")), 1.0)
_dependency_status_cache: dict[str, tuple[float, str]] = {}


async def _probe_dependency(name: str, probe: Callable[[], bool]) -> str:
    cached = _dependency_status_cache.get(name)
    now = time.time()
    if cached and now - cached[0] < DEPENDENCY_CHECK_CACHE_SECONDS:
        return cached[1]

    try:
        ok = await asyncio.wait_for(asyncio.to_thread(probe), timeout=DEPENDENCY_CHECK_TIMEOUT_SECONDS)
        status = "ok" if ok else "error"
    except Exception:
        status = "error"

    _dependency_status_cache[name] = (time.time(), status)
    return status


def _minio_health_url() -> str:
    endpoint = os.getenv("MINIO_ENDPOINT", "localhost:9000").strip() or "localhost:9000"
    if "://" not in endpoint:
        endpoint = f"http://{endpoint}"
    parsed = urlparse(endpoint)
    scheme = parsed.scheme or "http"
    netloc = parsed.netloc or parsed.path
    return f"{scheme}://{netloc}/minio/health/live"


def _probe_minio() -> bool:
    with urlopen(_minio_health_url(), timeout=DEPENDENCY_CHECK_TIMEOUT_SECONDS) as response:
        return 200 <= response.status < 300


async def _build_health_result(
    db: AsyncSession = Depends(get_db_session),
    redis_client: Redis = Depends(get_redis_client),
) -> HealthCheck:
    REQUEST_COUNTER.inc()
    HEALTHCHECK_COUNTER.inc()
    with HEALTHCHECK_DURATION.time():
        result = HealthCheck(status="ok")

        if is_db_temporarily_unavailable():
            result.status = "degraded"
            result.postgres = "error"
        else:
            try:
                await db.execute(text("SELECT 1"))
                result.postgres = "ok"
            except Exception as exc:
                result.status = "degraded"
                result.postgres = "error"
                mark_db_unavailable(exc, "Database health check failed")

        try:
            await redis_client.ping()
            result.redis = "ok"
        except Exception:
            result.status = "degraded"
            result.redis = "error"

        neo4j_status, chroma_status, minio_status = await asyncio.gather(
            _probe_dependency("neo4j", lambda: GraphStore.get_instance().ping()),
            _probe_dependency("chroma", lambda: VectorStore.get_instance().ping()),
            _probe_dependency("minio", _probe_minio),
        )

        result.neo4j = neo4j_status
        if result.neo4j == "error":
            result.status = "degraded"

        result.chroma = chroma_status
        if result.chroma == "error":
            result.status = "degraded"

        result.minio = minio_status
        if result.minio == "error":
            result.status = "degraded"

        return result


@router.get("/health", response_model=ApiResponse)
async def health_check(
    db: AsyncSession = Depends(get_db_session),
    redis_client: Redis = Depends(get_redis_client),
) -> ApiResponse:
    result = await _build_health_result(db=db, redis_client=redis_client)
    return ApiResponse(data=result)


@router.get("/health/live", response_model=ApiResponse)
async def health_live() -> ApiResponse:
    return ApiResponse(data=with_status_label({"status": "ok"}))


@router.get("/health/ready", response_model=ApiResponse)
async def health_ready(
    db: AsyncSession = Depends(get_db_session),
    redis_client: Redis = Depends(get_redis_client),
) -> JSONResponse:
    result = await _build_health_result(db=db, redis_client=redis_client)
    payload = ApiResponse(data=result).model_dump()
    status_code = 200 if result.status == "ok" else 503
    return JSONResponse(status_code=status_code, content=payload)


@router.get("/metrics")
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
