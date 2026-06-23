"""Langfuse 追踪辅助工具."""

from __future__ import annotations

import asyncio
import functools
import os
from typing import Any, Callable

from backend.common.logger import get_logger
from backend.common.settings import get_settings

logger = get_logger("tracing")
_langfuse_client = None


def init_langfuse() -> None:
    global _langfuse_client

    settings = get_settings()
    enabled = settings.langfuse_enabled
    if not enabled:
        logger.info("Langfuse tracing is disabled.")
        return

    try:
        from langfuse import Langfuse

        _langfuse_client = Langfuse(
            public_key=os.getenv("LANGFUSE_PUBLIC_KEY", settings.raw.get("langfuse", {}).get("public_key", "")),
            secret_key=os.getenv("LANGFUSE_SECRET_KEY", settings.raw.get("langfuse", {}).get("secret_key", "")),
            host=os.getenv("LANGFUSE_HOST", settings.raw.get("langfuse", {}).get("host", "https://cloud.langfuse.com")),
        )
        logger.info("Langfuse client initialized successfully.")
    except ImportError:
        logger.warning("langfuse package not installed, tracing disabled.")
    except Exception as exc:
        logger.error("Failed to init Langfuse: %s", exc)


def get_langfuse():
    return _langfuse_client


def trace_llm_call(name: str | None = None, metadata: dict[str, Any] | None = None) -> Callable:
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs):
            client = get_langfuse()
            if client is None:
                return await func(*args, **kwargs)

            trace_name = name or f"{func.__module__}.{func.__qualname__}"
            with client.trace(name=trace_name, metadata=metadata) as trace:
                span = trace.span(name=trace_name)
                try:
                    result = await func(*args, **kwargs)
                    span.end(output={"status": "success"})
                    return result
                except Exception as exc:
                    span.end(output={"status": "error", "error": str(exc)})
                    raise

        @functools.wraps(func)
        def sync_wrapper(*args, **kwargs):
            client = get_langfuse()
            if client is None:
                return func(*args, **kwargs)

            trace_name = name or f"{func.__module__}.{func.__qualname__}"
            with client.trace(name=trace_name, metadata=metadata) as trace:
                span = trace.span(name=trace_name)
                try:
                    result = func(*args, **kwargs)
                    span.end(output={"status": "success"})
                    return result
                except Exception as exc:
                    span.end(output={"status": "error", "error": str(exc)})
                    raise

        return async_wrapper if asyncio.iscoroutinefunction(func) else sync_wrapper

    return decorator
