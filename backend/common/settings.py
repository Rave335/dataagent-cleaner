"""Runtime settings loader backed by config/settings.yaml plus environment overrides."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _settings_path() -> Path:
    return _project_root() / "config" / "settings.yaml"


def _expand_env(value: Any) -> Any:
    if isinstance(value, str):
        pattern = re.compile(r"\$\{([^:}]+)(?::([^}]*))?\}")

        def replace(match: re.Match[str]) -> str:
            env_name = match.group(1)
            default = match.group(2) or ""
            return os.getenv(env_name, default)

        return pattern.sub(replace, value)
    if isinstance(value, dict):
        return {key: _expand_env(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_expand_env(item) for item in value]
    return value


def _load_yaml_settings() -> dict[str, Any]:
    path = _settings_path()
    if not path.exists():
        return {}
    content = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return _expand_env(content)


@dataclass(frozen=True)
class RuntimeSettings:
    raw: dict[str, Any]

    @property
    def database_url(self) -> str:
        return os.getenv("DATABASE_URL", self.raw.get("postgresql", {}).get("url", "postgresql+asyncpg://dataclean:dataclean123@localhost:5432/dataclean"))

    @property
    def redis_url(self) -> str:
        return os.getenv("REDIS_URL", self.raw.get("redis", {}).get("url", "redis://localhost:6379/0"))

    @property
    def celery_broker_url(self) -> str:
        return os.getenv("CELERY_BROKER_URL", self.raw.get("celery", {}).get("broker_url", "redis://localhost:6379/1"))

    @property
    def celery_result_backend(self) -> str:
        return os.getenv("CELERY_RESULT_BACKEND", self.raw.get("celery", {}).get("result_backend", "redis://localhost:6379/2"))

    @property
    def neo4j_uri(self) -> str:
        return os.getenv("NEO4J_URI", self.raw.get("neo4j", {}).get("uri", "bolt://localhost:7687"))

    @property
    def neo4j_user(self) -> str:
        return os.getenv("NEO4J_USER", self.raw.get("neo4j", {}).get("user", "neo4j"))

    @property
    def neo4j_password(self) -> str:
        return os.getenv("NEO4J_PASSWORD", self.raw.get("neo4j", {}).get("password", "neo4j123"))

    @property
    def neo4j_database(self) -> str:
        return os.getenv("NEO4J_DATABASE", self.raw.get("neo4j", {}).get("database", "neo4j"))

    @property
    def chroma_host(self) -> str:
        return os.getenv("CHROMA_HOST", self.raw.get("chroma", {}).get("host", "localhost"))

    @property
    def chroma_port(self) -> int:
        return int(os.getenv("CHROMA_PORT", str(self.raw.get("chroma", {}).get("port", 8001))))

    @property
    def chroma_auth_token(self) -> str:
        return os.getenv("CHROMA_AUTH_TOKEN", self.raw.get("chroma", {}).get("auth_token", "chroma123"))

    @property
    def app_log_level(self) -> str:
        return os.getenv("APP_LOG_LEVEL", self.raw.get("app", {}).get("log_level", "INFO"))

    @property
    def langfuse_enabled(self) -> bool:
        value = os.getenv("LANGFUSE_ENABLED")
        if value is not None:
            return value.lower() == "true"
        return str(self.raw.get("langfuse", {}).get("enabled", False)).lower() == "true"

    @property
    def prometheus_enabled(self) -> bool:
        return str(self.raw.get("prometheus", {}).get("enabled", True)).lower() == "true"


@lru_cache(maxsize=1)
def get_settings() -> RuntimeSettings:
    return RuntimeSettings(raw=_load_yaml_settings())
