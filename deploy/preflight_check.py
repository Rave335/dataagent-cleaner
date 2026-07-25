from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import urlopen

import asyncpg
import redis.asyncio as redis
from cryptography.fernet import Fernet
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def load_environment(env_file: Path | None) -> Path:
    target = env_file or (PROJECT_ROOT / ".env")
    load_dotenv(target, override=True)
    return target


from backend.common.settings import get_settings
from backend.knowledge.graph_store import GraphStore
from backend.knowledge.vector_store import VectorStore


@dataclass
class CheckResult:
    name: str
    status: str
    message: str
    detail: dict[str, str] | None = None


def _status_icon(status: str) -> str:
    return {
        "ok": "[OK]",
        "warn": "[WARN]",
        "error": "[FAIL]",
    }.get(status, "[INFO]")


def _normalize_postgres_dsn(dsn: str) -> str:
    if dsn.startswith("postgresql+asyncpg://"):
        return "postgresql://" + dsn.split("://", 1)[1]
    return dsn


def _placeholder_values() -> set[str]:
    return {
        "",
        "change-me-in-production",
        "replace-with-your-deepseek-api-key",
        "replace-with-a-strong-postgres-password",
        "replace-with-a-strong-neo4j-password",
        "replace-with-a-long-random-token",
        "replace-with-minio-access-key",
        "replace-with-a-long-random-secret",
        "replace-with-a-long-random-fernet-key",
        "replace-with-a-random-admin-password",
        "dataclean123",
        "neo4j123",
        "chroma123",
        "minioadmin",
        "admin123",
    }


def _is_placeholder(value: str | None) -> bool:
    if value is None:
        return True
    normalized = value.strip()
    if normalized in _placeholder_values():
        return True
    return normalized.startswith("replace-with-")


def _read_env_file(env_path: Path) -> CheckResult:
    if not env_path.exists():
        return CheckResult("env_file", "error", f"缺少环境文件: {env_path}")
    return CheckResult("env_file", "ok", f"已检测到环境文件: {env_path}")


def _check_env_file_syntax(env_path: Path) -> CheckResult:
    malformed_lines: list[int] = []
    for line_number, raw_line in enumerate(env_path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "=" not in raw_line:
            malformed_lines.append(line_number)

    if malformed_lines:
        return CheckResult(
            "env_file_syntax",
            "error",
            f"Invalid env file lines: {', '.join(str(line) for line in malformed_lines)}",
        )
    return CheckResult("env_file_syntax", "ok", "Environment file syntax is valid.")


def _check_security_settings() -> list[CheckResult]:
    results: list[CheckResult] = []
    secret_key = os.getenv("SECRET_KEY", "")
    encryption_key = os.getenv("ENCRYPTION_KEY", "")
    admin_password = os.getenv("ADMIN_PASSWORD", "")
    jwt_expire = int(os.getenv("JWT_EXPIRE_MINUTES", "60") or "60")
    refresh_expire = int(os.getenv("JWT_REFRESH_EXPIRE_MINUTES", "10080") or "10080")
    cors_origins = os.getenv("CORS_ALLOW_ORIGINS", "")
    auth_require_redis = os.getenv("AUTH_REQUIRE_REDIS", "").strip().lower()

    if len(secret_key) < 32 or _is_placeholder(secret_key):
        results.append(CheckResult("secret_key", "error", "SECRET_KEY 未达到上线要求，需至少 32 位且不能使用占位值。"))
    else:
        results.append(CheckResult("secret_key", "ok", "SECRET_KEY 长度与内容符合预期。"))

    try:
        Fernet(encryption_key.encode("utf-8"))
        if _is_placeholder(encryption_key):
            raise ValueError("placeholder")
        results.append(CheckResult("encryption_key", "ok", "ENCRYPTION_KEY 格式有效。"))
    except Exception:
        results.append(CheckResult("encryption_key", "error", "ENCRYPTION_KEY 不是有效的 Fernet key。"))

    if _is_placeholder(admin_password):
        results.append(CheckResult("admin_password", "error", "ADMIN_PASSWORD 仍是默认值或占位值。"))
    else:
        results.append(CheckResult("admin_password", "ok", "管理员密码已替换。"))

    if jwt_expire > 60:
        results.append(CheckResult("jwt_expire", "warn", f"JWT_EXPIRE_MINUTES={jwt_expire}，建议不超过 60 分钟。"))
    else:
        results.append(CheckResult("jwt_expire", "ok", f"JWT_EXPIRE_MINUTES={jwt_expire}。"))

    if refresh_expire > 60 * 24 * 7:
        results.append(CheckResult("jwt_refresh_expire", "warn", f"JWT_REFRESH_EXPIRE_MINUTES={refresh_expire}，建议结合轮换策略复核。"))
    else:
        results.append(CheckResult("jwt_refresh_expire", "ok", f"JWT_REFRESH_EXPIRE_MINUTES={refresh_expire}。"))

    if "*" in cors_origins:
        results.append(CheckResult("cors", "error", "CORS_ALLOW_ORIGINS 不能包含通配符 *。"))
    elif "localhost" in cors_origins or "127.0.0.1" in cors_origins:
        results.append(CheckResult("cors", "warn", "CORS_ALLOW_ORIGINS 仍包含本地地址，上线前需替换为正式域名。"))
    else:
        results.append(CheckResult("cors", "ok", "CORS_ALLOW_ORIGINS 已收敛为明确域名。"))

    if auth_require_redis != "true":
        results.append(CheckResult("auth_require_redis", "warn", "AUTH_REQUIRE_REDIS 当前不是 true；上线前应开启。"))
    else:
        results.append(CheckResult("auth_require_redis", "ok", "AUTH_REQUIRE_REDIS 已开启。"))

    return results


def _check_service_credentials() -> list[CheckResult]:
    required = {
        "DEEPSEEK_API_KEY": "模型密钥",
        "POSTGRES_PASSWORD": "PostgreSQL 密码",
        "NEO4J_PASSWORD": "Neo4j 密码",
        "CHROMA_AUTH_TOKEN": "Chroma Token",
        "MINIO_ACCESS_KEY": "MinIO Access Key",
        "MINIO_SECRET_KEY": "MinIO Secret Key",
    }
    results: list[CheckResult] = []
    for env_name, label in required.items():
        value = os.getenv(env_name, "")
        if _is_placeholder(value):
            results.append(CheckResult(env_name.lower(), "error", f"{label} 仍是占位值或默认值。"))
        else:
            results.append(CheckResult(env_name.lower(), "ok", f"{label} 已配置。"))
    return results


def _check_runtime_dirs() -> list[CheckResult]:
    results: list[CheckResult] = []
    for env_name in ("CLEANING_INPUT_DIR", "CLEANING_OUTPUT_DIR", "CLEANING_PREVIEW_DIR"):
        raw = os.getenv(env_name, "")
        path = Path(raw)
        if raw and path.exists():
            results.append(CheckResult(env_name.lower(), "ok", f"{env_name} 已存在: {path}"))
        else:
            results.append(CheckResult(env_name.lower(), "warn", f"{env_name} 不存在或未配置: {raw or '<empty>'}"))
    return results


async def _check_postgres() -> CheckResult:
    dsn = _normalize_postgres_dsn(os.getenv("DATABASE_URL", get_settings().database_url))
    try:
        conn = await asyncpg.connect(dsn=dsn, timeout=float(os.getenv("DATABASE_CONNECT_TIMEOUT_SECONDS", "1.0")))
        try:
            value = await conn.fetchval("SELECT 1")
        finally:
            await conn.close()
        if value == 1:
            return CheckResult("postgres", "ok", "PostgreSQL 连接成功。")
        return CheckResult("postgres", "error", "PostgreSQL 响应异常。")
    except Exception as exc:
        return CheckResult("postgres", "error", f"PostgreSQL 连接失败: {exc}")


async def _check_redis() -> CheckResult:
    url = os.getenv("REDIS_URL", get_settings().redis_url)
    client = redis.from_url(
        url,
        decode_responses=True,
        socket_connect_timeout=float(os.getenv("REDIS_SOCKET_CONNECT_TIMEOUT", "1.0")),
        socket_timeout=float(os.getenv("REDIS_SOCKET_TIMEOUT", "1.0")),
        retry_on_timeout=False,
    )
    try:
        ok = await client.ping()
        if ok:
            return CheckResult("redis", "ok", "Redis 连接成功。")
        return CheckResult("redis", "error", "Redis ping 未返回成功。")
    except Exception as exc:
        return CheckResult("redis", "error", f"Redis 连接失败: {exc}")
    finally:
        await client.aclose()


async def _check_neo4j() -> CheckResult:
    store = GraphStore()
    try:
        if await asyncio.to_thread(store.ping):
            return CheckResult("neo4j", "ok", "Neo4j 连接成功。")
        return CheckResult("neo4j", "error", "Neo4j 连通性检查失败。")
    except Exception as exc:
        return CheckResult("neo4j", "error", f"Neo4j 连接失败: {exc}")
    finally:
        store.close()


async def _check_chroma() -> CheckResult:
    store = VectorStore()
    try:
        if await asyncio.to_thread(store.ping):
            return CheckResult("chroma", "ok", "Chroma 连接成功。")
        return CheckResult("chroma", "error", "Chroma 连通性检查失败。")
    except Exception as exc:
        return CheckResult("chroma", "error", f"Chroma 连接失败: {exc}")


def _minio_health_url() -> str:
    endpoint = os.getenv("MINIO_ENDPOINT", "localhost:9000").strip() or "localhost:9000"
    if "://" not in endpoint:
        endpoint = f"http://{endpoint}"
    parsed = urlparse(endpoint)
    scheme = parsed.scheme or "http"
    netloc = parsed.netloc or parsed.path
    return f"{scheme}://{netloc}/minio/health/live"


def _probe_minio_status(url: str) -> CheckResult:
    try:
        with urlopen(url, timeout=float(os.getenv("HEALTH_DEPENDENCY_TIMEOUT_SECONDS", "1.0"))) as response:
            if 200 <= response.status < 300:
                return CheckResult("minio", "ok", f"MinIO 连接成功: {url}")
            return CheckResult("minio", "error", f"MinIO 返回异常状态码: {response.status}")
    except Exception as exc:
        return CheckResult("minio", "error", f"MinIO 连接失败: {exc}")


async def _check_minio() -> CheckResult:
    url = _minio_health_url()
    return await asyncio.to_thread(_probe_minio_status, url)


async def _check_api_health() -> CheckResult:
    api_port = int(os.getenv("API_PORT", "8000") or "8000")
    url = f"http://127.0.0.1:{api_port}/health"
    try:
        with urlopen(url, timeout=float(os.getenv("HEALTH_DEPENDENCY_TIMEOUT_SECONDS", "1.0"))) as response:
            payload = json.loads(response.read().decode("utf-8"))
        status = str(payload.get("status", "unknown"))
        if status == "ok":
            return CheckResult("api_health", "ok", f"API /health 返回 ok: {payload}", {"url": url})
        return CheckResult("api_health", "warn", f"API /health 返回 {status}: {payload}", {"url": url})
    except Exception as exc:
        return CheckResult("api_health", "warn", f"API /health 不可用: {exc}", {"url": url})


async def run_checks(*, env_path: Path, include_api: bool, config_only: bool) -> list[CheckResult]:
    results: list[CheckResult] = []
    results.append(_read_env_file(env_path))
    if env_path.exists():
        results.append(_check_env_file_syntax(env_path))
    results.extend(_check_security_settings())
    results.extend(_check_service_credentials())
    results.extend(_check_runtime_dirs())
    if not config_only:
        results.append(await _check_postgres())
        results.append(await _check_redis())
        results.append(await _check_neo4j())
        results.append(await _check_chroma())
        results.append(await _check_minio())
        if include_api:
            results.append(await _check_api_health())
    return results


def print_report(results: list[CheckResult], json_mode: bool) -> None:
    if json_mode:
        print(json.dumps([asdict(item) for item in results], ensure_ascii=False, indent=2))
        return

    for item in results:
        print(f"{_status_icon(item.status)} {item.name}: {item.message}")
    ok_count = sum(1 for item in results if item.status == "ok")
    warn_count = sum(1 for item in results if item.status == "warn")
    err_count = sum(1 for item in results if item.status == "error")
    print(f"\nSummary: ok={ok_count}, warn={warn_count}, error={err_count}")


def exit_code(results: list[CheckResult]) -> int:
    if any(item.status == "error" for item in results):
        return 2
    if any(item.status == "warn" for item in results):
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="DataAgent deployment preflight checks.")
    parser.add_argument("--json", action="store_true", help="输出 JSON 报告")
    parser.add_argument("--include-api", action="store_true", help="额外检测本地 API /health")
    parser.add_argument("--config-only", action="store_true", help="仅校验环境与安全配置，不检测服务连通性")
    parser.add_argument("--env-file", type=Path, default=None, help="指定待校验的环境文件")
    args = parser.parse_args()

    env_path = load_environment(args.env_file)
    results = asyncio.run(run_checks(env_path=env_path, include_api=args.include_api, config_only=args.config_only))
    print_report(results, json_mode=args.json)
    return exit_code(results)


if __name__ == "__main__":
    raise SystemExit(main())
