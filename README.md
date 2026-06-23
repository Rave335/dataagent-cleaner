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

1. Copy the example environment file:

```powershell
Copy-Item E:\DataAgent\.env.example E:\DataAgent\.env
```

2. Update at least these values before shared or production use:

- `SECRET_KEY`
- `DEEPSEEK_API_KEY`
- `POSTGRES_PASSWORD`
- `NEO4J_PASSWORD`
- `CHROMA_AUTH_TOKEN`
- `MINIO_SECRET_KEY`
- `ADMIN_PASSWORD`

3. For production, ensure `SECRET_KEY` is at least 32 characters.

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

```powershell
cd E:\DataAgent
E:\DataAgent\.venv\Scripts\python.exe -m pytest E:\DataAgent\tests -q
```

## Docker Deployment

### 1. Prepare environment

```powershell
cd E:\DataAgent
Copy-Item .env.example .env
```

### 2. Start infrastructure and application containers

```powershell
cd E:\DataAgent\deploy
docker compose up -d --build
```

This deployment starts:

- `api`
- `worker`
- `postgres`
- `redis`
- `neo4j`
- `chroma`
- `minio`

### 3. Verify services

```powershell
curl http://localhost:8000/health
curl http://localhost:8000/metrics
```

## Deployment Notes

- `deploy/scripts/start-api.sh` runs `alembic upgrade head` before starting the API when `RUN_MIGRATIONS_ON_START=true`.
- API and worker share runtime data through the `runtime_data` Docker volume.
- Chroma internal service port is `8000`; external mapped port defaults to `8001`.
- Redis token revocation and refresh-token state have in-memory fallback when Redis is unavailable, but production should treat Redis as required.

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
