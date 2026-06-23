#!/usr/bin/env bash
set -euo pipefail

export PYTHONPATH=/app

mkdir -p /app/runtime/inputs /app/runtime/outputs /app/runtime/previews /app/runtime/logs

exec celery -A backend.tasks.celery_app.celery_app worker \
  --loglevel "${CELERY_LOG_LEVEL:-INFO}" \
  --queues "${CELERY_QUEUES:-cleaning,evolve}"
