"""Data source API routes."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.auth import AuthenticatedUser, require_permission
from backend.api.dependencies import get_db_session, is_db_temporarily_unavailable, mark_db_unavailable
from backend.models.schemas import ApiResponse, DataSourceCreate, DataSourceRead
from backend.models.service import create_data_source, get_data_source, list_data_sources

router = APIRouter(prefix="/data-sources", tags=["data-sources"])


@router.post("", response_model=ApiResponse)
async def create_data_source_route(
    payload: DataSourceCreate = Body(...),
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("data_sources:write")),
) -> ApiResponse:
    del user
    if is_db_temporarily_unavailable():
        raise HTTPException(status_code=503, detail="数据库暂时不可用")
    data_source = await create_data_source(
        db,
        name=payload.name,
        source_type=payload.source_type,
        connection_info=payload.connection_info,
        description=payload.description,
    )
    return ApiResponse(data=DataSourceRead.model_validate(data_source))


@router.get("", response_model=ApiResponse)
async def list_data_sources_route(
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("data_sources:read")),
) -> ApiResponse:
    del user
    if is_db_temporarily_unavailable():
        raise HTTPException(status_code=503, detail="数据库暂时不可用")
    try:
        data_sources = await list_data_sources(db)
    except Exception as exc:
        mark_db_unavailable(exc, "Data source listing failed")
        raise HTTPException(status_code=503, detail="数据库暂时不可用") from exc
    return ApiResponse(data=[DataSourceRead.model_validate(item) for item in data_sources])


@router.get("/{data_source_id}", response_model=ApiResponse)
async def get_data_source_route(
    data_source_id: str,
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("data_sources:read")),
) -> ApiResponse:
    del user
    if is_db_temporarily_unavailable():
        raise HTTPException(status_code=503, detail="数据库暂时不可用")
    data_source = await get_data_source(db, uuid.UUID(data_source_id))
    if data_source is None:
        raise HTTPException(status_code=404, detail="数据源不存在")
    return ApiResponse(data=DataSourceRead.model_validate(data_source))
