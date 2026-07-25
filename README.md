# DataAgent Cleaner

DataAgent Cleaner is a multi-agent data cleaning backend built around FastAPI, LangGraph, Celery, PostgreSQL, Redis, Neo4j, Chroma, and Iceberg-oriented lakehouse capabilities.

## Current Scope

- Multi-agent cleaning workflow: `Profiler -> RuleCaller -> Sanitizer -> Validator -> Evolver`
- JWT authentication with RBAC, refresh token rotation, and logout revocation
- Upload -> preview -> confirm -> clean task flow
- Rule governance, monitoring endpoints, and rollback API entrypoint
- Dockerized API and worker deployment assets

## Project Layout

- `E:\DataAgent\backend` - API, agents, orchestration, models, tasks, knowledge layer
- `E:\DataAgent\config` - workflows, prompts, rules, runtime settings
- `E:\DataAgent\deploy` - Docker Compose, Dockerfiles, startup scripts
- `E:\DataAgent\alembic` - database migrations
- `E:\DataAgent\tests` - smoke and regression tests

## Environment Setup

1. Local development uses `E:\DataAgent\.env`:

```powershell
Copy-Item E:\DataAgent\.env.example E:\DataAgent\.env
```

2. Production should not reuse the local `.env`. Generate a separate production env file:

```powershell
cd E:\DataAgent
E:\DataAgent\.venv\Scripts\python.exe E:\DataAgent\deploy\generate_production_env.py
```

This creates `E:\DataAgent\.env.production.local` with fresh secrets, `AUTH_REQUIRE_REDIS=true`, production-safe defaults, and a default Docker memory budget of 40GB.

3. Update at least these values before shared or production use:

- `SECRET_KEY`
- `ENCRYPTION_KEY`
- `DEEPSEEK_API_KEY`
- `POSTGRES_PASSWORD`
- `NEO4J_PASSWORD`
- `CHROMA_AUTH_TOKEN`
- `MINIO_ACCESS_KEY`
- `MINIO_SECRET_KEY`
- `ADMIN_PASSWORD`
- `CORS_ALLOW_ORIGINS`

3. Production minimums:

- `SECRET_KEY` must be at least 32 characters
- `ENCRYPTION_KEY` must be a valid Fernet key
- `JWT_EXPIRE_MINUTES` should stay at `60` or lower unless you also enforce stronger session controls
- `JWT_REFRESH_EXPIRE_MINUTES` should be explicitly set and reviewed together with logout / rotation policy
- `CORS_ALLOW_ORIGINS` must be narrowed to the actual frontend domains
- do not keep any placeholder passwords in `.env`
- set `AUTH_REQUIRE_REDIS=true` for shared, staging, or production environments

4. Generate secure keys on Windows:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## Local Python Run

### API

```powershell
cd E:\DataAgent
E:\DataAgent\.venv\Scripts\python.exe -m uvicorn backend.api.main:app --host 0.0.0.0 --port 8000
```

### Celery Worker

```powershell
cd E:\DataAgent
E:\DataAgent\.venv\Scripts\python.exe -m celery -A backend.tasks.celery_app.celery_app worker --loglevel INFO --queues cleaning,evolve
```

### Tests

Install dev test tooling when needed:

```powershell
cd E:\DataAgent
E:\DataAgent\.venv\Scripts\python.exe -m pip install -e .[dev]
```

Quick smoke validation without `pytest`:

```powershell
cd E:\DataAgent
E:\DataAgent\.venv\Scripts\python.exe E:\DataAgent\tests\smoke\run_smoke.py
```

Deployment preflight validation:

```powershell
cd E:\DataAgent
E:\DataAgent\.venv\Scripts\python.exe E:\DataAgent\deploy\preflight_check.py --env-file E:\DataAgent\.env.production.local --config-only
E:\DataAgent\.venv\Scripts\python.exe E:\DataAgent\deploy\preflight_check.py --env-file E:\DataAgent\.env.production.local --include-api
```

Full pytest suite:

```powershell
cd E:\DataAgent
E:\DataAgent\.venv\Scripts\python.exe -m pytest E:\DataAgent\tests -q
```

## Docker Deployment

### 1. Prepare environment

Local development keeps using `.env`. For production-style deployment, generate or prepare `E:\DataAgent\.env.production.local` and then review every value:

```powershell
cd E:\DataAgent
E:\DataAgent\.venv\Scripts\python.exe E:\DataAgent\deploy\generate_production_env.py
```

Before `docker compose up`, replace or confirm every sensitive value in `.env.production.local`, especially:

- `SECRET_KEY`
- `ENCRYPTION_KEY`
- `POSTGRES_PASSWORD`
- `NEO4J_PASSWORD`
- `CHROMA_AUTH_TOKEN`
- `MINIO_ACCESS_KEY`
- `MINIO_SECRET_KEY`
- `ADMIN_PASSWORD`
- `CORS_ALLOW_ORIGINS`

### 2. Start infrastructure and application containers

```powershell
cd E:\DataAgent\deploy
docker compose --env-file ../.env.production.local up -d --build
```

To launch only the five middleware services:

```powershell
cd E:\DataAgent\deploy
docker compose --env-file ../.env.production.local up -d postgres redis neo4j chroma minio
```

Default total memory budget for the full stack is 40GB via `API_MEM_LIMIT + WORKER_MEM_LIMIT + POSTGRES_MEM_LIMIT + REDIS_MEM_LIMIT + NEO4J_MEM_LIMIT + CHROMA_MEM_LIMIT + MINIO_MEM_LIMIT`.

This deployment starts:

- `api`
- `worker`
- `postgres`
- `redis`
- `neo4j`
- `chroma`
- `minio`

By default, only `nginx` is bound to all interfaces. The API and middleware ports are bound to `127.0.0.1` unless you override `*_BIND_IP` in `.env.production.local`.

### 3. Verify services

```powershell
curl http://localhost:8000/health
curl http://localhost:8000/health/ready
curl http://localhost:8000/metrics
E:\DataAgent\.venv\Scripts\python.exe E:\DataAgent\deploy\preflight_check.py --include-api
```

The `/health` response should report dependency states. `/health/ready` should return HTTP `200` only when `postgres`, `redis`, `neo4j`, `chroma`, and `minio` are all ready.

## Deployment Notes

- `deploy/scripts/start-api.sh` runs `alembic upgrade head` before starting the API when `RUN_MIGRATIONS_ON_START=true`.
- API and worker share runtime data through the `runtime_data` Docker volume.
- Chroma internal service port is `8000`; external mapped port defaults to `8001`.
- Redis token revocation and refresh-token state have in-memory fallback when Redis is unavailable, but production should treat Redis as required.
- In development, `AUTH_REQUIRE_REDIS=false` allows local fallback token state. In staging/production, set `AUTH_REQUIRE_REDIS=true` so login, refresh, and logout fail closed when Redis is unavailable.
- The backend now derives a stable fallback encryption key from `SECRET_KEY` only for development convenience; production should always set `ENCRYPTION_KEY` explicitly.
- TLS termination is still expected to be handled by an external gateway or reverse proxy in front of FastAPI, Neo4j, Redis, and MinIO.

## Known Gaps

- Full online integration with PostgreSQL, Redis, Neo4j, Chroma, MinIO, and Iceberg still needs a complete environment validation pass.
- Spark execution is not yet a full distributed production path.
- CI/CD, image hardening, dashboarding, and alerting are not yet complete.

## Recommended Next Steps

1. Run `docker compose up -d --build`
2. Verify `/health` reaches `ok` across infrastructure services
3. Submit a real cleaning task through the API
4. Validate Celery task execution and persistence
5. Perform one end-to-end rollback test against a real lakehouse target
