"""FastAPI entrypoint for DataAgent-Cleaner."""

from __future__ import annotations

import asyncio
import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

from backend.api.dependencies import AsyncSessionLocal, close_resources, increment_rate_limit, is_redis_temporarily_unavailable
from backend.api.routes import (
    auth_router,
    cleaning_router,
    data_sources_router,
    health_router,
    knowledge_router,
    monitor_router,
    rules_router,
    users_router,
)
from backend.common.logger import setup_logger
from backend.common.security import decode_access_token, extract_bearer_token
from backend.common.tracing import init_langfuse
from backend.models.service import create_api_audit_log

logger = setup_logger("dataagent", os.getenv("APP_LOG_LEVEL", "INFO"))
AUDIT_EXCLUDED_PATHS = {"/docs", "/redoc", "/openapi.json", "/metrics", "/health", "/health/live", "/health/ready"}
RATE_LIMIT_EXCLUDED_PATHS = {"/health", "/health/live", "/health/ready", "/metrics", "/", "/docs", "/redoc", "/openapi.json"}
_audit_persistence_disabled = False


def _cors_origins() -> list[str]:
    raw_value = os.getenv(
        "CORS_ALLOW_ORIGINS",
        "http://127.0.0.1:5173,http://127.0.0.1:5174,http://localhost:5173,http://localhost:5174",
    )
    return [item.strip() for item in raw_value.split(",") if item.strip()]


def _parse_optional_uuid(value: str | None) -> uuid.UUID | None:
    if not value:
        return None
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return None


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting DataAgent-Cleaner API.")
    init_langfuse()
    from backend.data_engine.image_ocr_processor import prewarm_ocr_reader
    prewarm_ocr_reader(["ch_sim", "en"], gpu=False)
    logger.info("EasyOCR reader pre-warmed.")
    yield
    await close_resources()
    logger.info("Stopped DataAgent-Cleaner API.")


app = FastAPI(
    title="DataAgent-Cleaner",
    version="0.1.0",
    description="Enterprise multi-agent data cleaning API.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)


async def _persist_audit_log(
    *,
    path: str,
    method: str,
    status_code: int,
    client_ip: str,
    request_id: str | None,
    authorization: str | None,
    query_params: dict[str, str],
    content_type: str | None,
    user_agent: str | None,
) -> None:
    global _audit_persistence_disabled
    if _audit_persistence_disabled or is_redis_temporarily_unavailable():
        return

    claims: dict | None = None
    token = extract_bearer_token(authorization)
    if token:
        try:
            claims = decode_access_token(token)
        except Exception:
            claims = None

    username = claims.get("username") if claims else None
    user_id_text = claims.get("user_id") if claims else None
    user_id = _parse_optional_uuid(user_id_text)

    try:
        async with AsyncSessionLocal() as session:
            await create_api_audit_log(
                session,
                path=path,
                method=method,
                status_code=status_code,
                client_ip=client_ip,
                username=username,
                user_id=user_id,
                user_agent=user_agent,
                detail={
                    "request_id": request_id,
                    "query": query_params,
                    "content_type": content_type,
                },
            )
    except Exception as exc:
        _audit_persistence_disabled = True
        logger.warning("Skipping audit log persistence for %s %s: %s", method, path, exc)


@app.middleware("http")
async def request_context_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    request.state.request_id = request_id

    client_ip = request.client.host if request.client else "unknown"
    path = request.url.path

    if path not in RATE_LIMIT_EXCLUDED_PATHS:
        bucket = f"dataagent:ratelimit:{client_ip}:{path}"
        current, ttl = await increment_rate_limit(bucket=bucket, limit=120, window_seconds=60)
        if current > 120:
            return JSONResponse(
                status_code=429,
                content={
                    "code": 429,
                    "message": f"请求过于频繁，请在 {ttl} 秒后重试。",
                    "data": {"request_id": request_id},
                },
                headers={"X-Request-ID": request_id},
            )

    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


@app.middleware("http")
async def audit_middleware(request: Request, call_next):
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        path = request.url.path
        client_ip = request.client.host if request.client else "-"
        request_id = getattr(request.state, "request_id", None)
        logger.info(
            "audit request_id=%s path=%s method=%s status=%s client=%s",
            request_id,
            path,
            request.method,
            status_code,
            client_ip,
        )

        if path in AUDIT_EXCLUDED_PATHS:
            continue_flag = False
        else:
            continue_flag = True

        if continue_flag:
            asyncio.create_task(
                _persist_audit_log(
                    path=path,
                    method=request.method,
                    status_code=status_code,
                    client_ip=client_ip,
                    request_id=request_id,
                    authorization=request.headers.get("Authorization"),
                    query_params=dict(request.query_params),
                    content_type=request.headers.get("Content-Type"),
                    user_agent=request.headers.get("User-Agent"),
                )
            )


app.include_router(health_router)
app.include_router(auth_router)
app.include_router(cleaning_router)
app.include_router(data_sources_router)
app.include_router(users_router)
app.include_router(monitor_router)
app.include_router(rules_router)
app.include_router(knowledge_router)


@app.get("/")
async def root() -> dict[str, str]:
    return {"name": "DataAgent-Cleaner", "status": "running"}
