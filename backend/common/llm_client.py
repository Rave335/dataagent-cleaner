"""Shared OpenAI-compatible LLM client — singleton to avoid FD leaks from per-call clients."""

from __future__ import annotations

import os
import threading

from openai import AsyncOpenAI

_client: AsyncOpenAI | None = None
_lock = threading.Lock()


def get_llm_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        with _lock:
            if _client is None:
                api_key = os.getenv("DEEPSEEK_API_KEY", "")
                base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
                _client = AsyncOpenAI(api_key=api_key, base_url=base_url)
    return _client
