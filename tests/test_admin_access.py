from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient
from pytest import MonkeyPatch

from backend.api.main import app
from backend.common.security import create_access_token
from backend.common.local_auth_store import ensure_default_local_admin, get_local_user_by_id


def _token(role: str, username: str = "admin", user_id: str = "00000000-0000-0000-0000-000000000001") -> str:
    return create_access_token(
        f"{username}-sub",
        extra_claims={
            "username": username,
            "role": role,
            "user_id": user_id,
        },
    )


def test_admin_role_permissions_are_visible() -> None:
    client = TestClient(app)
    response = client.get(
        "/admin/roles/admin/permissions",
        headers={"Authorization": f"Bearer {_token('admin')}"},
    )
    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["role"] == "admin"
    assert "cleaning:execute" in payload["permissions"]


def test_admin_permissions_catalog_is_visible() -> None:
    client = TestClient(app)
    response = client.get(
        "/admin/permissions",
        headers={"Authorization": f"Bearer {_token('admin')}"},
    )
    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["items"]
    assert any(item["code"] == "rules:manage" for item in payload["items"])


def test_admin_role_permissions_update_endpoint_exists() -> None:
    client = TestClient(app)
    response = client.put(
        "/admin/roles/viewer/permissions",
        json={"permissions": ["cleaning:read", "data_sources:read"]},
        headers={"Authorization": f"Bearer {_token('admin')}"},
    )
    assert response.status_code in {200, 503}


def test_viewer_cannot_access_admin_lists() -> None:
    client = TestClient(app)
    response = client.get(
        "/admin/users",
        headers={"Authorization": f"Bearer {_token('viewer', 'viewer')}"},
    )
    assert response.status_code == 403 or response.status_code == 503


def test_register_requires_database_connection() -> None:
    client = TestClient(app)
    response = client.post(
        "/admin/users/register",
        json={"username": "new_user", "password": "password123"},
    )
    assert response.status_code in {200, 409, 503}


def test_admin_lists_use_local_fallback(monkeypatch: MonkeyPatch) -> None:
    store_path = "E:/DataAgent/runtime/tests/admin-fallback-users.json"
    monkeypatch.setenv("LOCAL_AUTH_STORE_PATH", store_path)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://invalid:invalid@127.0.0.1:1/invalid")

    asyncio.run(ensure_default_local_admin())

    client = TestClient(app)
    response = client.get(
        "/admin/users",
        headers={"Authorization": f"Bearer {_token('admin')}"},
    )
    assert response.status_code == 200
    payload = response.json()["data"]
    assert any(item["username"] == "admin" for item in payload)

    admin_id = next(item["id"] for item in payload if item["username"] == "admin")
    detail_response = client.get(
        f"/admin/users/{admin_id}",
        headers={"Authorization": f"Bearer {_token('admin')}"},
    )
    assert detail_response.status_code == 200
    assert detail_response.json()["data"]["username"] == "admin"
