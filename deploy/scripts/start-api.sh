#!/usr/bin/env bash
set -euo pipefail

export PYTHONPATH=/app

mkdir -p /app/runtime/inputs /app/runtime/outputs /app/runtime/previews /app/runtime/logs

if [[ "${RUN_MIGRATIONS_ON_START:-true}" == "true" ]]; then
  alembic upgrade head
fi

exec uvicorn backend.api.main:app \
  --host "${API_HOST:-0.0.0.0}" \
  --port "${API_PORT:-8000}"
