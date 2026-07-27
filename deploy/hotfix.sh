#!/bin/bash
# 快速热修复脚本 — 只更新代码文件，不重建镜像
# 适用场景: 改了几行 Python 代码，想快速验证
# 注意: 容器重建(docker compose up -d)后这些修改会丢失，需要正式部署

set -euo pipefail

SERVER="ubuntu@150.158.17.232"
SSH_KEY="$HOME/.ssh/claude_temp_key"
SSH_OPTS="-i $SSH_KEY -o StrictHostKeyChecking=accept-new"
PROJECT_DIR="/home/ubuntu/DataAgent"

RED='\033[0;31m'
GREEN='\033[0;32m'
NC='\033[0m'
log() { echo -e "${GREEN}[$(date +%H:%M:%S)]${NC} $1"; }

# 要更新的文件列表 (相对于项目根目录)
FILES=(
    "backend/data_engine/pandas_processor.py"
    "backend/data_engine/text_serializer.py"
    "backend/data_engine/image_ocr_processor.py"
    "backend/api/routes/cleaning.py"
    "backend/api/routes/data_sources.py"
    "backend/api/main.py"
    "backend/api/auth.py"
    "backend/tasks/cleaning_tasks.py"
    "backend/agents/ocr_agent.py"
    "backend/models/db_models.py"
    "backend/models/service.py"
    "pyproject.toml"
)

# 目标容器
TARGETS=("dataagent-api" "dataagent-worker")

for file in "${FILES[@]}"; do
    if [ -f "$file" ]; then
        log "Uploading $file..."
        scp $SSH_OPTS "$file" "$SERVER:$PROJECT_DIR/$file"
    fi
done

for container in "${TARGETS[@]}"; do
    log "Copying to $container..."
    for file in "${FILES[@]}"; do
        container_path="/app/$file"
        if [ -f "$file" ]; then
            ssh $SSH_OPTS "$SERVER" "docker cp $PROJECT_DIR/$file $container:$container_path" 2>/dev/null || true
        fi
    done
    log "Restarting $container..."
    ssh $SSH_OPTS "$SERVER" "docker restart $container"
done

log "Hotfix applied. Checking health..."
sleep 15
curl -sf "http://150.158.17.232/health/ready" > /dev/null && log "API healthy" || echo "Health check failed, check logs"
