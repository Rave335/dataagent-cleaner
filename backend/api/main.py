"""FastAPI entrypoint for DataAgent-Cleaner."""

from __future__ import annotations

import os
import uuid
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from backend.api.dependencies import AsyncSessionLocal, close_resources, increment_rate_limit
from backend.api.routes import auth_router, cleaning_router, data_sources_router, health_router, monitor_router, rules_router
from backend.common.logger import setup_logger
from backend.common.security import decode_access_token, extract_bearer_token
from backend.common.tracing import init_langfuse
from backend.models.service import create_api_audit_log

load_dotenv()

logger = setup_logger("dataagent", os.getenv("APP_LOG_LEVEL", "INFO"))
AUDIT_EXCLUDED_PATHS = {"/docs", "/redoc", "/openapi.json", "/metrics"}
RATE_LIMIT_EXCLUDED_PATHS = {"/health", "/metrics", "/", "/docs", "/redoc", "/openapi.json"}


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
    yield
    await close_resources()
    logger.info("Stopped DataAgent-Cleaner API.")


app = FastAPI(
    title="DataAgent-Cleaner",
    version="0.1.0",
    description="Enterprise multi-agent data cleaning API.",
    lifespan=lifespan,
)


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
                    "message": f"Rate limit exceeded. Retry in {ttl}s.",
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
            claims: dict | None = None
            token = extract_bearer_token(request.headers.get("Authorization"))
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
                        method=request.method,
                        status_code=status_code,
                        client_ip=client_ip,
                        username=username,
                        user_id=user_id,
                        user_agent=request.headers.get("User-Agent"),
                        detail={
                            "request_id": request_id,
                            "query": dict(request.query_params),
                            "content_type": request.headers.get("Content-Type"),
                        },
                    )
            except Exception as exc:
                logger.warning("Skipping audit log persistence for %s %s: %s", request.method, path, exc)


app.include_router(health_router)
app.include_router(auth_router)
app.include_router(cleaning_router)
app.include_router(data_sources_router)
app.include_router(monitor_router)
app.include_router(rules_router)


@app.get("/")
async def root() -> dict[str, str]:
    return {"name": "DataAgent-Cleaner", "status": "running"}
