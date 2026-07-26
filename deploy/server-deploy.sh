#!/bin/bash
# DataAgent 服务器部署脚本
# 用法: ./deploy/server-deploy.sh [api|worker|all]
# 示例: ./deploy/server-deploy.sh api    # 只更新 API
#       ./deploy/server-deploy.sh all    # 更新所有

set -euo pipefail

SERVER="ubuntu@150.158.17.232"
SSH_KEY="$HOME/.ssh/claude_temp_key"
SSH_OPTS="-i $SSH_KEY -o StrictHostKeyChecking=accept-new"
COMPOSE_FILE="deploy/docker-compose.server.yml"
PROJECT_DIR="/home/ubuntu/DataAgent"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

log() { echo -e "${GREEN}[$(date +%H:%M:%S)]${NC} $1"; }
warn() { echo -e "${YELLOW}[WARN]${NC} $1"; }

SERVICE="${1:-all}"

build_and_deploy() {
    local svc="$1"
    local img_name="deploy-${svc}:latest"

    log "Building $svc image locally..."
    docker build -t "$img_name" -f "deploy/Dockerfile.${svc}" . 2>&1 | tail -5

    log "Exporting $img_name to tar..."
    docker save "$img_name" | gzip > "/tmp/dataagent-${svc}.tar.gz"
    local size=$(du -h "/tmp/dataagent-${svc}.tar.gz" | cut -f1)
    log "Image size: $size"

    log "Uploading to server..."
    scp $SSH_OPTS "/tmp/dataagent-${svc}.tar.gz" "$SERVER:/tmp/"

    log "Loading image on server..."
    ssh $SSH_OPTS "$SERVER" "docker load < /tmp/dataagent-${svc}.tar.gz && rm /tmp/dataagent-${svc}.tar.gz"

    rm "/tmp/dataagent-${svc}.tar.gz"
    log "$svc image deployed"
}

restart_service() {
    local svc="$1"
    log "Restarting $svc on server..."
    ssh $SSH_OPTS "$SERVER" "cd $PROJECT_DIR && docker compose -f $COMPOSE_FILE up -d --no-deps --force-recreate $svc"
}

# ============================================

if [ "$SERVICE" = "all" ] || [ "$SERVICE" = "api" ]; then
    build_and_deploy "api"
    restart_service "api"
fi

if [ "$SERVICE" = "all" ] || [ "$SERVICE" = "worker" ]; then
    build_and_deploy "worker"
    restart_service "worker"
fi

if [ "$SERVICE" = "nginx" ]; then
    build_and_deploy "nginx"
    restart_service "nginx"
fi

log "Deploy complete. Checking health..."
sleep 10
curl -sf "http://150.158.17.232/health/ready" > /dev/null && log "API is healthy" || warn "API health check failed"
