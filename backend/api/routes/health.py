"""Health check and metrics endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.dependencies import get_db_session, get_redis_client
from backend.knowledge.graph_store import GraphStore
from backend.knowledge.vector_store import VectorStore
from backend.models.schemas import HealthCheck

router = APIRouter(tags=["health"])

REQUEST_COUNTER = Counter("dataagent_http_requests_total", "Total HTTP requests handled by DataAgent.")
HEALTHCHECK_COUNTER = Counter("dataagent_healthcheck_total", "Health check endpoint calls.")
HEALTHCHECK_DURATION = Histogram("dataagent_healthcheck_duration_seconds", "Health check latency.")


@router.get("/health", response_model=HealthCheck)
async def health_check(
    db: AsyncSession = Depends(get_db_session),
    redis_client: Redis = Depends(get_redis_client),
) -> HealthCheck:
    REQUEST_COUNTER.inc()
    HEALTHCHECK_COUNTER.inc()
    with HEALTHCHECK_DURATION.time():
        result = HealthCheck(status="ok")

        try:
            await db.execute(text("SELECT 1"))
            result.postgres = "ok"
        except Exception:
            result.status = "degraded"
            result.postgres = "error"

        try:
            await redis_client.ping()
            result.redis = "ok"
        except Exception:
            result.status = "degraded"
            result.redis = "error"

        try:
            result.neo4j = "ok" if GraphStore().ping() else "error"
            if result.neo4j == "error":
                result.status = "degraded"
        except Exception:
            result.neo4j = "error"
            result.status = "degraded"

        try:
            result.chroma = "ok" if VectorStore().ping() else "error"
            if result.chroma == "error":
                result.status = "degraded"
        except Exception:
            result.chroma = "error"
            result.status = "degraded"
        return result


@router.get("/metrics")
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
