"""Operational monitoring API routes."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.auth import AuthenticatedUser, get_authenticated_user_id, require_permission
from backend.api.dependencies import get_db_session, get_redis_client, is_redis_temporarily_unavailable
from backend.core.graph_state import derive_node_states, read_node_progress
from backend.data_engine.lake_io import LakeIO
from backend.models.db_models import ExecutionLog, QualityReport
from backend.models.schemas import (
    ApiResponse,
    CleaningTaskRead,
    ExecutionLogRead,
    QualityReportRead,
    RollbackRequest,
    RollbackResult,
)
from backend.models.service import get_cleaning_task

router = APIRouter(prefix="/monitor", tags=["monitor"])


@router.get("/tasks/{task_id}", response_model=ApiResponse)
async def task_monitor(
    task_id: str,
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("monitor:read")),
) -> ApiResponse:
    owner_user_id = get_authenticated_user_id(user)
    try:
        task_uuid = uuid.UUID(task_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="任务不存在") from exc
    task = await get_cleaning_task(db, task_uuid, owner_user_id=owner_user_id)
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    task_payload = CleaningTaskRead.model_validate(task).model_dump()

    node_states = None
    if task.status in ("pending", "running"):
        node_states = await read_node_progress(task_id)
    if not node_states:
        node_states = derive_node_states((task.agent_topology or {}).get("node_history"))
    if node_states:
        task_payload["node_states"] = node_states

    return ApiResponse(data={"task": task_payload})


@router.get("/tasks/{task_id}/quality", response_model=ApiResponse)
async def task_quality(
    task_id: str,
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("monitor:read")),
) -> ApiResponse:
    owner_user_id = get_authenticated_user_id(user)
    try:
        task_uuid = uuid.UUID(task_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="任务不存在") from exc
    if await get_cleaning_task(db, task_uuid, owner_user_id=owner_user_id) is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    result = await db.execute(
        select(QualityReport).where(QualityReport.task_id == task_uuid).order_by(QualityReport.created_at.desc())
    )
    reports = [QualityReportRead.model_validate(item) for item in result.scalars().all()]
    return ApiResponse(data={"task_id": task_id, "quality_reports": reports})


@router.get("/tasks/{task_id}/logs", response_model=ApiResponse)
async def task_logs(
    task_id: str,
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("monitor:read")),
) -> ApiResponse:
    owner_user_id = get_authenticated_user_id(user)
    try:
        task_uuid = uuid.UUID(task_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="任务不存在") from exc
    if await get_cleaning_task(db, task_uuid, owner_user_id=owner_user_id) is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    result = await db.execute(
        select(ExecutionLog).where(ExecutionLog.task_id == task_uuid).order_by(ExecutionLog.created_at.asc())
    )
    logs = [ExecutionLogRead.model_validate(item) for item in result.scalars().all()]
    return ApiResponse(data={"task_id": task_id, "logs": logs})


@router.get("/tasks/{task_id}/events", response_model=ApiResponse)
async def task_events(
    task_id: str,
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("monitor:read")),
) -> ApiResponse:
    owner_user_id = get_authenticated_user_id(user)
    try:
        task_uuid = uuid.UUID(task_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="任务不存在") from exc
    if await get_cleaning_task(db, task_uuid, owner_user_id=owner_user_id) is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    if is_redis_temporarily_unavailable():
        return ApiResponse(data={"task_id": task_id, "events": []})
    redis_client = await get_redis_client()
    events = await redis_client.lrange(f"dataagent:task:{task_id}:events", 0, 200)
    return ApiResponse(data={"task_id": task_id, "events": events})


@router.post("/rollback", response_model=ApiResponse)
async def rollback_table(
    payload: RollbackRequest,
    user: AuthenticatedUser = Depends(require_permission("monitor:manage")),
) -> ApiResponse:
    del user
    lake_io = LakeIO()
    success = lake_io.rollback(
        table_name=payload.table_name,
        namespace=payload.namespace,
        snapshot_id=payload.snapshot_id,
    )
    result = RollbackResult(
        table_name=payload.table_name,
        namespace=payload.namespace,
        snapshot_id=payload.snapshot_id,
        success=success,
    )
    if not success:
        raise HTTPException(status_code=400, detail=result.model_dump())
    return ApiResponse(data=result)
