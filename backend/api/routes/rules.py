"""Rule governance API routes."""

from __future__ import annotations

import uuid

import yaml
from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.auth import AuthenticatedUser, require_permission
from backend.api.dependencies import get_db_session, is_db_temporarily_unavailable, mark_db_unavailable
from backend.models.db_models import RuleVersion
from backend.models.schemas import ApiResponse, RuleVersionCreate, RuleVersionRead

router = APIRouter(prefix="/rules", tags=["rules"])


@router.get("", response_model=ApiResponse)
async def list_rules(
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("rules:read")),
) -> ApiResponse:
    del user
    if is_db_temporarily_unavailable():
        raise HTTPException(status_code=503, detail="数据库暂时不可用")
    try:
        result = await db.execute(select(RuleVersion).order_by(RuleVersion.created_at.desc()))
    except Exception as exc:
        mark_db_unavailable(exc, "Rule listing failed")
        raise HTTPException(status_code=503, detail="数据库暂时不可用") from exc
    rules = [RuleVersionRead.model_validate(item) for item in result.scalars().all()]
    return ApiResponse(data=rules)


@router.post("", response_model=ApiResponse)
async def create_rule_version(
    payload: RuleVersionCreate = Body(...),
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("rules:manage")),
) -> ApiResponse:
    del user
    if is_db_temporarily_unavailable():
        raise HTTPException(status_code=503, detail="数据库暂时不可用")
    next_version_result = await db.execute(
        select(RuleVersion)
        .where(RuleVersion.rule_name == payload.rule_name)
        .order_by(RuleVersion.version.desc())
        .limit(1)
    )
    latest = next_version_result.scalar_one_or_none()
    next_version = int(latest.version) + 1 if latest else 1
    rule = RuleVersion(
        rule_name=payload.rule_name,
        rule_type=payload.rule_type,
        version=next_version,
        definition=payload.definition,
        source=payload.source,
        evolved_from=payload.evolved_from,
    )
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    return ApiResponse(data=RuleVersionRead.model_validate(rule))


@router.get("/{rule_name}", response_model=ApiResponse)
async def get_rule_versions(
    rule_name: str,
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("rules:read")),
) -> ApiResponse:
    del user
    if is_db_temporarily_unavailable():
        raise HTTPException(status_code=503, detail="数据库暂时不可用")
    result = await db.execute(
        select(RuleVersion).where(RuleVersion.rule_name == rule_name).order_by(RuleVersion.version.desc())
    )
    rules = [RuleVersionRead.model_validate(item) for item in result.scalars().all()]
    return ApiResponse(data=rules)


@router.post("/{rule_id}/activate", response_model=ApiResponse)
async def activate_rule_version(
    rule_id: str,
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("rules:manage")),
) -> ApiResponse:
    del user
    if is_db_temporarily_unavailable():
        raise HTTPException(status_code=503, detail="数据库暂时不可用")
    rule = await db.get(RuleVersion, uuid.UUID(rule_id))
    if rule is None:
        raise HTTPException(status_code=404, detail="Rule version not found")

    await db.execute(update(RuleVersion).where(RuleVersion.rule_name == rule.rule_name).values(is_active=False))
    rule.is_active = True
    await db.commit()
    await db.refresh(rule)
    return ApiResponse(data={"rule_id": str(rule.id), "rule_name": rule.rule_name, "activated_version": rule.version})


@router.post("/{rule_id}/deactivate", response_model=ApiResponse)
async def deactivate_rule_version(
    rule_id: str,
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("rules:manage")),
) -> ApiResponse:
    del user
    if is_db_temporarily_unavailable():
        raise HTTPException(status_code=503, detail="数据库暂时不可用")
    rule = await db.get(RuleVersion, uuid.UUID(rule_id))
    if rule is None:
        raise HTTPException(status_code=404, detail="Rule version not found")

    rule.is_active = False
    await db.commit()
    await db.refresh(rule)
    return ApiResponse(data={"rule_id": str(rule.id), "rule_name": rule.rule_name, "deactivated_version": rule.version})


@router.post("/preview", response_model=ApiResponse)
async def preview_rule(
    rule_definition: dict = Body(...),
    user: AuthenticatedUser = Depends(require_permission("rules:manage")),
) -> ApiResponse:
    del user
    if is_db_temporarily_unavailable():
        raise HTTPException(status_code=503, detail="数据库暂时不可用")
    try:
        yaml.safe_dump(rule_definition, sort_keys=False)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ApiResponse(data={"status": "preview_ok", "rule_definition": rule_definition})


@router.post("/import", response_model=ApiResponse)
async def import_rule_file(
    content: str = Body(..., embed=True),
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("rules:manage")),
) -> ApiResponse:
    del user
    if is_db_temporarily_unavailable():
        raise HTTPException(status_code=503, detail="数据库暂时不可用")
    try:
        payload = yaml.safe_load(content)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"YAML 格式无效：{exc}") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Rule YAML must be a mapping")

    rule_name = str(payload.get("rule_name") or payload.get("name") or "unnamed_rule")
    rule_type = str(payload.get("rule_type") or payload.get("type") or "custom")
    definition = payload.get("definition") or payload
    create_payload = RuleVersionCreate(rule_name=rule_name, rule_type=rule_type, definition=definition, source="yaml")
    return await create_rule_version(create_payload, db)
