"""Canonical permission catalog and default role grants."""

from __future__ import annotations

from collections.abc import Iterable

PERMISSION_CATALOG: dict[str, str] = {
    "cleaning:read": "查看清洗任务和结果",
    "cleaning:execute": "执行清洗工作流",
    "data_sources:read": "查看数据源",
    "data_sources:write": "创建和修改数据源",
    "monitor:read": "查看监控面板",
    "monitor:manage": "管理监控配置",
    "rules:read": "查看规则",
    "rules:manage": "创建和维护规则",
}

DEFAULT_ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {
    "admin": tuple(PERMISSION_CATALOG.keys()),
    "operator": (
        "cleaning:read",
        "cleaning:execute",
        "data_sources:read",
        "data_sources:write",
        "monitor:read",
        "monitor:manage",
        "rules:read",
    ),
    "viewer": (
        "cleaning:read",
        "data_sources:read",
        "monitor:read",
        "rules:read",
    ),
}

ROLE_NAMES: tuple[str, ...] = tuple(DEFAULT_ROLE_PERMISSIONS.keys())


def normalize_role_name(role_name: str) -> str:
    return role_name.strip().lower()


def normalize_permissions(permissions: Iterable[str] | None) -> list[str]:
    normalized: list[str] = []
    seen: set[str] = set()
    for permission in permissions or []:
        candidate = str(permission).strip()
        if not candidate or candidate not in PERMISSION_CATALOG or candidate in seen:
            continue
        seen.add(candidate)
        normalized.append(candidate)
    return normalized


def get_default_permissions(role_name: str) -> list[str]:
    return list(DEFAULT_ROLE_PERMISSIONS.get(normalize_role_name(role_name), ()))
