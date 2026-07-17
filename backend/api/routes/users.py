"""用户、角色、权限和审计查询API路由."""

from __future__ import annotations

from datetime import datetime, timezone
import uuid

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.auth import AuthenticatedUser, require_admin
from backend.api.dependencies import get_db_session, is_db_temporarily_unavailable, mark_db_unavailable
from backend.common.permissions import PERMISSION_CATALOG, get_default_permissions, normalize_permissions, normalize_role_name
from backend.common.local_auth_store import (
    build_role_read,
    ensure_default_local_admin,
    get_local_user_by_id,
    list_local_users,
    update_local_user_role,
    upsert_local_user,
)
from backend.common.security import hash_password
from backend.models.schemas import (
    ApiAuditLogRead,
    ApiAuditLogSummary,
    ApiResponse,
    PageRequest,
    PageResponse,
    PermissionCatalogRead,
    PermissionDescriptorRead,
    RolePermissionUpdateRequest,
    RolePermissionUpdateResponse,
    RoleRead,
    UpdateUserRoleRequest,
    UserAccountCreateResponse,
    UserAccountDetailRead,
    UserRegisterRequest,
    UserRolePermissionRead,
    UserRoleUpdateResponse,
)
from backend.models.service import (
    count_api_audit_logs,
    create_user_account_with_role_name,
    get_api_audit_log,
    get_role_by_name,
    get_role_permissions,
    get_user_account,
    list_api_audit_logs,
    list_roles,
    list_user_accounts,
    replace_role_permissions,
    update_user_role,
)

router = APIRouter(prefix="/admin", tags=["admin"])


def _require_db_ready() -> None:
    if is_db_temporarily_unavailable():
        raise HTTPException(status_code=503, detail="数据库暂时不可用")


def _serialize_role_permissions(role_name: str, permissions: list[str]) -> UserRolePermissionRead:
    return UserRolePermissionRead(role=normalize_role_name(role_name), permissions=permissions)


def _build_static_role(role_name: str) -> RoleRead:
    normalized_name = normalize_role_name(role_name)
    return build_role_read(normalized_name)


@router.get("/permissions", response_model=ApiResponse)
async def list_permissions_endpoint(user: AuthenticatedUser = Depends(require_admin)) -> ApiResponse:
    del user
    items = [PermissionDescriptorRead(code=code, label=label) for code, label in PERMISSION_CATALOG.items()]
    return ApiResponse(data=PermissionCatalogRead(items=items))


@router.get("/roles", response_model=ApiResponse)
async def list_roles_endpoint(
    active_only: bool = Query(False),
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_admin),
) -> ApiResponse:
    del user
    if is_db_temporarily_unavailable():
        await ensure_default_local_admin()
        local_users = await list_local_users(active_only=active_only)
        roles = {"admin", "operator", "viewer"}
        roles.update(user.role for user in local_users)
        return ApiResponse(data=[_build_static_role(role_name) for role_name in sorted(roles)])
    try:
        roles = await list_roles(db, active_only=active_only)
    except Exception as exc:
        mark_db_unavailable(exc, "Role listing failed")
        roles = [_build_static_role(role_name) for role_name in ("admin", "operator", "viewer")]
    return ApiResponse(data=[RoleRead.model_validate(item) for item in roles])


@router.get("/roles/{role_name}", response_model=ApiResponse)
async def get_role_endpoint(
    role_name: str,
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_admin),
) -> ApiResponse:
    del user
    try:
        role = await get_role_by_name(db, role_name)
    except Exception as exc:
        mark_db_unavailable(exc, "Role lookup failed")
        role = None
    if role is None:
        normalized_name = normalize_role_name(role_name)
        if normalized_name in {"admin", "operator", "viewer"}:
            return ApiResponse(data=_build_static_role(normalized_name))
        raise HTTPException(status_code=404, detail="角色不存在")
    return ApiResponse(data=RoleRead.model_validate(role))


@router.get("/roles/{role_name}/permissions", response_model=ApiResponse)
async def get_role_permissions_endpoint(
    role_name: str,
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_admin),
) -> ApiResponse:
    del user
    if is_db_temporarily_unavailable():
        return ApiResponse(data=_serialize_role_permissions(role_name, get_default_permissions(role_name)))
    try:
        permissions = await get_role_permissions(db, role_name=role_name)
    except Exception as exc:
        mark_db_unavailable(exc, "Role permission lookup failed")
        permissions = get_default_permissions(role_name)
    return ApiResponse(data=_serialize_role_permissions(role_name, permissions))


@router.put("/roles/{role_name}/permissions", response_model=ApiResponse)
async def update_role_permissions_endpoint(
    role_name: str,
    payload: RolePermissionUpdateRequest = Body(...),
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_admin),
) -> ApiResponse:
    del user
    if is_db_temporarily_unavailable():
        return ApiResponse(data=RolePermissionUpdateResponse(role=normalize_role_name(role_name), permissions=normalize_permissions(payload.permissions)))
    normalized_permissions = normalize_permissions(payload.permissions)
    try:
        updated_permissions = await replace_role_permissions(
            db,
            role_name=normalize_role_name(role_name),
            permissions=normalized_permissions,
        )
    except Exception as exc:
        mark_db_unavailable(exc, "Role permission update failed")
        return ApiResponse(data=RolePermissionUpdateResponse(role=normalize_role_name(role_name), permissions=normalized_permissions))
    return ApiResponse(data=RolePermissionUpdateResponse(role=normalize_role_name(role_name), permissions=updated_permissions))


@router.get("/users", response_model=ApiResponse)
async def list_users_endpoint(
    active_only: bool = Query(False),
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_admin),
) -> ApiResponse:
    del user
    if is_db_temporarily_unavailable():
        local_users = await list_local_users(active_only=active_only)
        return ApiResponse(
            data=[
                UserAccountDetailRead(
                    id=user.id,
                    username=user.username,
                    display_name=user.display_name,
                    is_active=user.is_active,
                    last_login_at=user.last_login_at,
                    created_at=user.created_at,
                    updated_at=user.updated_at,
                    role=_build_static_role(user.role),
                ).model_dump()
                for user in local_users
            ]
        )
    try:
        users = await list_user_accounts(db, active_only=active_only)
    except Exception as exc:
        mark_db_unavailable(exc, "User listing failed")
        return ApiResponse(data=[])
    return ApiResponse(
        data=[
            UserAccountDetailRead.model_validate(item).model_dump()
            for item in users
        ]
    )


@router.get("/users/{user_id}", response_model=ApiResponse)
async def get_user_endpoint(
    user_id: str,
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_admin),
) -> ApiResponse:
    del user
    if is_db_temporarily_unavailable():
        try:
            user_uuid = uuid.UUID(user_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="用户 ID 无效") from exc
        local_user = await get_local_user_by_id(user_uuid)
        if local_user is None:
            raise HTTPException(status_code=404, detail="用户不存在")
        return ApiResponse(
            data=UserAccountDetailRead(
                id=local_user.id,
                username=local_user.username,
                display_name=local_user.display_name,
                is_active=local_user.is_active,
                last_login_at=local_user.last_login_at,
                created_at=local_user.created_at,
                updated_at=local_user.updated_at,
                role=_build_static_role(local_user.role),
            )
        )
    try:
        user_uuid = uuid.UUID(user_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="用户 ID 无效") from exc
    account = await get_user_account(db, user_uuid)
    if account is None:
        raise HTTPException(status_code=404, detail="用户不存在")
    return ApiResponse(data=UserAccountDetailRead.model_validate(account))


@router.put("/users/{user_id}/role", response_model=ApiResponse)
async def update_user_role_endpoint(
    user_id: str,
    payload: UpdateUserRoleRequest = Body(...),
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_admin),
) -> ApiResponse:
    del user
    if is_db_temporarily_unavailable():
        try:
            user_uuid = uuid.UUID(user_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="用户 ID 无效") from exc
        updated = await update_local_user_role(user_uuid, payload.role)
        if updated is None:
            raise HTTPException(status_code=404, detail="用户不存在")
        return ApiResponse(
            data=UserRoleUpdateResponse(
                id=updated.id,
                username=updated.username,
                role=normalize_role_name(payload.role),
                updated_at=updated.updated_at,
            )
        )
    if normalize_role_name(payload.role) not in {"admin", "operator", "viewer"}:
        raise HTTPException(status_code=400, detail=f"角色无效：{payload.role}。仅支持 admin、operator、viewer")
    try:
        user_uuid = uuid.UUID(user_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="用户 ID 无效") from exc
    try:
        updated = await update_user_role(db, user_id=user_uuid, role_name=normalize_role_name(payload.role))
    except Exception as exc:
        mark_db_unavailable(exc, "User role update failed")
        return ApiResponse(
            data=UserRoleUpdateResponse(
                id=user_id,
                username=user_id,
                role=normalize_role_name(payload.role),
                updated_at=datetime.now(timezone.utc),
            )
        )
    if updated is None:
        raise HTTPException(status_code=404, detail="用户不存在")
    return ApiResponse(
        data=UserRoleUpdateResponse(
            id=updated.id,
            username=updated.username,
            role=normalize_role_name(payload.role),
            updated_at=updated.updated_at,
        )
    )


@router.post("/users/register", response_model=ApiResponse)
async def register_user_endpoint(
    payload: UserRegisterRequest = Body(...),
    db: AsyncSession = Depends(get_db_session),
) -> ApiResponse:
    requested_role = normalize_role_name(payload.role or "operator")
    if requested_role not in {"operator", "viewer"}:
        raise HTTPException(status_code=400, detail="注册角色仅支持操作员或观察者")
    if is_db_temporarily_unavailable():
        account = await upsert_local_user(
            username=payload.username,
            password_hash=hash_password(payload.password),
            role_name=requested_role,
            display_name=payload.display_name,
            is_active=True,
        )
        return ApiResponse(
            data=UserAccountCreateResponse(
                id=account.id,
                username=account.username,
                display_name=account.display_name,
                role=RoleRead.model_validate(_build_static_role(account.role)),
                is_active=account.is_active,
                created_at=account.created_at,
                updated_at=account.updated_at,
            )
        )
    try:
        account = await create_user_account_with_role_name(
            db,
            username=payload.username,
            password_hash=hash_password(payload.password),
            role_name=requested_role,
            display_name=payload.display_name,
        )
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="用户名已存在") from exc
    except Exception as exc:
        mark_db_unavailable(exc, "User registration failed")
        account = await upsert_local_user(
            username=payload.username,
            password_hash=hash_password(payload.password),
            role_name=requested_role,
            display_name=payload.display_name,
            is_active=True,
        )
        return ApiResponse(
            data=UserAccountCreateResponse(
                id=account.id,
                username=account.username,
                display_name=account.display_name,
                role=RoleRead.model_validate(_build_static_role(account.role)),
                is_active=account.is_active,
                created_at=account.created_at,
                updated_at=account.updated_at,
            )
        )
    refreshed_account = await get_user_account(db, account.id)
    if refreshed_account is None or refreshed_account.role is None:
        raise HTTPException(status_code=500, detail="用户注册已完成，但角色信息加载失败")
    return ApiResponse(
        data=UserAccountCreateResponse(
            id=refreshed_account.id,
            username=refreshed_account.username,
            display_name=refreshed_account.display_name,
            role=RoleRead.model_validate(refreshed_account.role),
            is_active=refreshed_account.is_active,
            created_at=refreshed_account.created_at,
            updated_at=refreshed_account.updated_at,
        )
    )


@router.get("/audits", response_model=ApiResponse)
async def list_audits_endpoint(
    request: PageRequest = Depends(),
    username: str | None = Query(default=None),
    path: str | None = Query(default=None),
    method: str | None = Query(default=None),
    user_id: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_admin),
) -> ApiResponse:
    del user
    if is_db_temporarily_unavailable():
        return ApiResponse(data=PageResponse(total=0, page=request.page, page_size=request.page_size, items=[]).model_dump())
    parsed_user_id = None
    if user_id:
        try:
            parsed_user_id = uuid.UUID(user_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="user_id 参数无效") from exc
    try:
        total = await count_api_audit_logs(
            db,
            username=username,
            path=path,
            method=method,
            user_id=parsed_user_id,
        )
        items = await list_api_audit_logs(
            db,
            limit=request.page_size,
            offset=(request.page - 1) * request.page_size,
            username=username,
            path=path,
            method=method,
            user_id=parsed_user_id,
        )
    except Exception as exc:
        mark_db_unavailable(exc, "Audit listing failed")
        return ApiResponse(data=PageResponse(total=0, page=request.page, page_size=request.page_size, items=[]).model_dump())
    return ApiResponse(data=PageResponse(total=total, page=request.page, page_size=request.page_size, items=[ApiAuditLogSummary.model_validate(item).model_dump() for item in items]).model_dump())


@router.get("/audits/{audit_id}", response_model=ApiResponse)
async def get_audit_endpoint(
    audit_id: str,
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_admin),
) -> ApiResponse:
    del user
    _require_db_ready()
    try:
        audit_uuid = uuid.UUID(audit_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="审计记录 ID 无效") from exc
    record = await get_api_audit_log(db, audit_uuid)
    if record is None:
        raise HTTPException(status_code=404, detail="审计日志不存在")
    return ApiResponse(data=ApiAuditLogRead.model_validate(record))
