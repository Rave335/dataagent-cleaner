#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

mkdir -p runtime/logs

echo "=== 启动后端 API (端口 8200) ==="
uv run uvicorn backend.api.main:app --host 0.0.0.0 --port 8200 > runtime/logs/backend.log 2>&1 &
API_PID=$!
echo "  API PID: $API_PID"

echo "=== 启动 Celery Worker ==="
uv run celery -A backend.tasks.celery_app worker --pool=solo --queues cleaning,evolve --loglevel=INFO > runtime/logs/celery.log 2>&1 &
WORKER_PID=$!
echo "  Worker PID: $WORKER_PID"

echo "=== 启动前端 (端口 5173) ==="
cd frontend
npx vite --host 0.0.0.0 --port 5173 > "$ROOT/runtime/logs/frontend.log" 2>&1 &
FRONTEND_PID=$!
echo "  Frontend PID: $FRONTEND_PID"

echo ""
echo "=== 全部启动完成 ==="
echo "  API:      http://localhost:8200"
echo "  Frontend: http://localhost:5173"
echo "  Logs:     $ROOT/runtime/logs/"
echo ""
echo "停止服务: kill $API_PID $WORKER_PID $FRONTEND_PID"
