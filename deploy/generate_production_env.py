from __future__ import annotations

import argparse
import secrets
from pathlib import Path

from cryptography.fernet import Fernet
from dotenv import dotenv_values

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _safe_token(length: int = 24) -> str:
    return secrets.token_urlsafe(length)


def _alpha_token(length: int = 24) -> str:
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    return "".join(secrets.choice(alphabet) for _ in range(length))


def _read_source_env(path: Path) -> dict[str, str]:
    values = dotenv_values(path)
    return {str(key): str(value) for key, value in values.items() if key and value is not None}


def _render_env(base: dict[str, str]) -> str:
    postgres_user = base.get("POSTGRES_USER", "dataclean")
    postgres_host = base.get("POSTGRES_HOST", "localhost")
    postgres_port = base.get("POSTGRES_PORT", "5432")
    postgres_db = base.get("POSTGRES_DB", "dataclean")
    postgres_password = _safe_token(24)

    neo4j_password = _safe_token(24)
    chroma_auth_token = _safe_token(32)
    minio_access_key = f"dataagent{_alpha_token(10)}"
    minio_secret_key = _safe_token(32)
    secret_key = _safe_token(48)
    encryption_key = Fernet.generate_key().decode("utf-8")
    admin_password = _safe_token(24)

    deepseek_api_key = base.get("DEEPSEEK_API_KEY", "")
    deepseek_base_url = base.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    deepseek_model = base.get("DEEPSEEK_MODEL", "deepseek-chat")

    return f"""# DataAgent-Cleaner generated production environment
# Generated from {base.get('__source__', '.env')}
# Review hostnames, domains, and external endpoints before deployment.

# DeepSeek / OpenAI-compatible LLM
DEEPSEEK_API_KEY={deepseek_api_key}
DEEPSEEK_BASE_URL={deepseek_base_url}
DEEPSEEK_MODEL={deepseek_model}

# PostgreSQL
POSTGRES_HOST={postgres_host}
POSTGRES_PORT={postgres_port}
POSTGRES_USER={postgres_user}
POSTGRES_PASSWORD={postgres_password}
POSTGRES_DB={postgres_db}
DATABASE_URL=postgresql+asyncpg://{postgres_user}:{postgres_password}@{postgres_host}:{postgres_port}/{postgres_db}

# Neo4j
NEO4J_URI={base.get('NEO4J_URI', 'bolt://localhost:7687')}
NEO4J_USER={base.get('NEO4J_USER', 'neo4j')}
NEO4J_PASSWORD={neo4j_password}
NEO4J_DATABASE={base.get('NEO4J_DATABASE', 'neo4j')}

# Chroma
CHROMA_HOST={base.get('CHROMA_HOST', 'localhost')}
CHROMA_PORT={base.get('CHROMA_PORT', '8001')}
CHROMA_PORT_INTERNAL={base.get('CHROMA_PORT_INTERNAL', '8000')}
CHROMA_AUTH_TOKEN={chroma_auth_token}
CHROMA_PERSIST_DIR={base.get('CHROMA_PERSIST_DIR', './chroma_data')}

# Redis / Celery
DATAAGENT_ENV_FILE=../.env.production.local
REDIS_URL={base.get('REDIS_URL', 'redis://localhost:6379/0')}
REDIS_SOCKET_CONNECT_TIMEOUT={base.get('REDIS_SOCKET_CONNECT_TIMEOUT', '0.5')}
REDIS_SOCKET_TIMEOUT={base.get('REDIS_SOCKET_TIMEOUT', '0.5')}
AUTH_REQUIRE_REDIS=true
CELERY_BROKER_URL={base.get('CELERY_BROKER_URL', 'redis://localhost:6379/1')}
CELERY_RESULT_BACKEND={base.get('CELERY_RESULT_BACKEND', 'redis://localhost:6379/2')}
CELERY_LOG_LEVEL={base.get('CELERY_LOG_LEVEL', 'INFO')}
CELERY_QUEUES={base.get('CELERY_QUEUES', 'cleaning,evolve')}

# Container memory limits
# Default total for api + worker + PostgreSQL + Redis + Neo4j + Chroma + MinIO = 40GB
API_MEM_LIMIT={base.get('API_MEM_LIMIT', '4g')}
WORKER_MEM_LIMIT={base.get('WORKER_MEM_LIMIT', '6g')}
POSTGRES_MEM_LIMIT={base.get('POSTGRES_MEM_LIMIT', '4g')}
REDIS_MEM_LIMIT={base.get('REDIS_MEM_LIMIT', '2g')}
NEO4J_MEM_LIMIT={base.get('NEO4J_MEM_LIMIT', '10g')}
CHROMA_MEM_LIMIT={base.get('CHROMA_MEM_LIMIT', '10g')}
MINIO_MEM_LIMIT={base.get('MINIO_MEM_LIMIT', '4g')}

# Runtime
CLEANING_INPUT_DIR={base.get('CLEANING_INPUT_DIR', 'E:/DataAgent/runtime/inputs')}
CLEANING_OUTPUT_DIR={base.get('CLEANING_OUTPUT_DIR', 'E:/DataAgent/runtime/outputs')}
CLEANING_PREVIEW_DIR={base.get('CLEANING_PREVIEW_DIR', 'E:/DataAgent/runtime/previews')}
FAIL_ON_TASK_PERSISTENCE_ERROR={base.get('FAIL_ON_TASK_PERSISTENCE_ERROR', 'true')}

# MinIO / Iceberg
MINIO_ENDPOINT={base.get('MINIO_ENDPOINT', 'localhost:9000')}
MINIO_ACCESS_KEY={minio_access_key}
MINIO_SECRET_KEY={minio_secret_key}
ICEBERG_WAREHOUSE={base.get('ICEBERG_WAREHOUSE', 's3://datalake/')}
ICEBERG_CATALOG={base.get('ICEBERG_CATALOG', 'jdbc')}

# Langfuse
LANGFUSE_ENABLED={base.get('LANGFUSE_ENABLED', 'false')}
LANGFUSE_PUBLIC_KEY={base.get('LANGFUSE_PUBLIC_KEY', '')}
LANGFUSE_SECRET_KEY={base.get('LANGFUSE_SECRET_KEY', '')}
LANGFUSE_HOST={base.get('LANGFUSE_HOST', 'https://cloud.langfuse.com')}

# Spark
SPARK_MASTER={base.get('SPARK_MASTER', 'local[*]')}
SPARK_APP_NAME={base.get('SPARK_APP_NAME', 'DataAgentCleaner')}

# Application
APP_ENV=production
APP_DEBUG=false
APP_LOG_LEVEL=INFO
API_HOST={base.get('API_HOST', '0.0.0.0')}
API_PORT={base.get('API_PORT', '8000')}
CORS_ALLOW_ORIGINS=https://dataagent.example.com
RUN_MIGRATIONS_ON_START={base.get('RUN_MIGRATIONS_ON_START', 'true')}

# Security
SECRET_KEY={secret_key}
ENCRYPTION_KEY={encryption_key}
JWT_ALGORITHM={base.get('JWT_ALGORITHM', 'HS256')}
JWT_EXPIRE_MINUTES={base.get('JWT_EXPIRE_MINUTES', '60')}
JWT_REFRESH_EXPIRE_MINUTES={base.get('JWT_REFRESH_EXPIRE_MINUTES', '10080')}
ADMIN_USERNAME={base.get('ADMIN_USERNAME', 'admin')}
ADMIN_PASSWORD={admin_password}
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate a production-ready env file for DataAgent.")
    parser.add_argument("--source", type=Path, default=PROJECT_ROOT / ".env", help="源环境文件")
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / ".env.production.local", help="输出环境文件")
    args = parser.parse_args()

    source_values = _read_source_env(args.source)
    source_values["__source__"] = str(args.source)
    rendered = _render_env(source_values)
    args.output.write_text(rendered, encoding="utf-8")
    print(f"generated: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
