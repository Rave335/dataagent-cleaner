from __future__ import annotations

import asyncio
from pathlib import Path

import backend.api.routes.auth as auth_routes
import backend.api.routes.users as user_routes
import backend.common.local_auth_store as local_auth_store
from fastapi.testclient import TestClient
from pytest import MonkeyPatch

from backend.api.main import app
from backend.common.local_auth_store import get_local_user_by_username, update_local_user_role
from backend.common.security import create_access_token, decrypt_field, encrypt_field


def _token(role: str, username: str) -> str:
    return create_access_token(
        f"{username}-sub",
        extra_claims={
            "username": username,
            "role": role,
            "user_id": "00000000-0000-0000-0000-000000000001",
        },
    )


async def _db_unavailable(*_args, **_kwargs):
    raise RuntimeError("db unavailable")


async def _no_db_user(*_args, **_kwargs):
    return None


def _configure_local_auth(monkeypatch: MonkeyPatch, store_path: Path, *, admin_username: str = "admin", admin_password: str = "admin123") -> None:
    monkeypatch.setenv("LOCAL_AUTH_STORE_PATH", str(store_path))
    monkeypatch.setenv("ADMIN_USERNAME", admin_username)
    monkeypatch.setenv("ADMIN_PASSWORD", admin_password)
    monkeypatch.setattr(local_auth_store, "_RESOLVED_STORE_PATH", None)
    monkeypatch.setattr(user_routes, "is_db_temporarily_unavailable", lambda: True)
    monkeypatch.setattr(auth_routes, "ensure_default_admin", _db_unavailable)
    monkeypatch.setattr(auth_routes, "get_user_by_username", _no_db_user)


def test_viewer_cannot_manage_rules() -> None:
    client = TestClient(app)
    response = client.post(
        "/rules/preview",
        json={"rule_definition": {"rule_name": "demo"}},
        headers={"Authorization": f"Bearer {_token('viewer', 'viewer')}"},
    )
    assert response.status_code == 403


def test_admin_can_manage_rules() -> None:
    client = TestClient(app)
    response = client.post(
        "/rules/preview",
        json={"rule_definition": {"rule_name": "demo"}},
        headers={"Authorization": f"Bearer {_token('admin', 'admin')}"},
    )
    assert response.status_code == 200


def test_login_returns_access_and_refresh_tokens() -> None:
    import os

    admin_username = os.getenv("ADMIN_USERNAME", "admin")
    admin_password = os.getenv("ADMIN_PASSWORD", "admin123")
    client = TestClient(app)
    response = client.post(
        "/auth/token",
        json={"username": admin_username, "password": admin_password, "role": "admin"},
    )
    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["access_token"]
    assert payload["refresh_token"]


def test_refresh_and_logout_flow() -> None:
    import os

    admin_username = os.getenv("ADMIN_USERNAME", "admin")
    admin_password = os.getenv("ADMIN_PASSWORD", "admin123")
    client = TestClient(app)
    login_response = client.post(
        "/auth/token",
        json={"username": admin_username, "password": admin_password, "role": "admin"},
    )
    assert login_response.status_code == 200
    tokens = login_response.json()["data"]
    assert tokens["session_id"]

    refresh_response = client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refresh_response.status_code == 200
    refreshed = refresh_response.json()["data"]
    assert refreshed["access_token"]
    assert refreshed["refresh_token"]
    assert refreshed["session_id"] == tokens["session_id"]

    logout_response = client.post(
        "/auth/logout",
        json={"refresh_token": refreshed["refresh_token"]},
        headers={"Authorization": f"Bearer {refreshed['access_token']}"},
    )
    assert logout_response.status_code == 200

    revoked_access_response = client.post(
        "/rules/preview",
        json={"rule_definition": {"rule_name": "demo"}},
        headers={"Authorization": f"Bearer {refreshed['access_token']}"},
    )
    assert revoked_access_response.status_code == 401


def test_session_list_and_revoke_flow() -> None:
    import os

    admin_username = os.getenv("ADMIN_USERNAME", "admin")
    admin_password = os.getenv("ADMIN_PASSWORD", "admin123")
    client = TestClient(app)
    login_response = client.post(
        "/auth/token",
        json={"username": admin_username, "password": admin_password, "role": "admin"},
    )
    assert login_response.status_code == 200
    tokens = login_response.json()["data"]
    session_id = tokens["session_id"]

    sessions_response = client.get("/auth/sessions", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert sessions_response.status_code == 200
    session_items = sessions_response.json()["data"]["items"]
    assert any(item["session_id"] == session_id for item in session_items)

    revoke_response = client.delete(
        f"/auth/sessions/{session_id}",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert revoke_response.status_code == 200

    revoked_access_response = client.post(
        "/rules/preview",
        json={"rule_definition": {"rule_name": "demo"}},
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert revoked_access_response.status_code == 401


def test_auth_requires_redis_when_enabled(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AUTH_REQUIRE_REDIS", "true")
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:1/0")

    client = TestClient(app)
    response = client.post(
        "/auth/token",
        json={"username": "admin", "password": "admin123", "role": "admin"},
    )
    assert response.status_code == 503
    assert "Redis" in response.json()["detail"]
    assert "请先确认 Redis 服务可用" in response.json()["detail"]


def test_field_encryption_stable_without_env_key(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.delenv("ENCRYPTION_KEY", raising=False)
    monkeypatch.setenv("SECRET_KEY", "0123456789abcdef0123456789abcdef")
    plaintext = "sensitive-data"
    ciphertext = encrypt_field(plaintext)
    assert ciphertext != plaintext
    assert decrypt_field(ciphertext) == plaintext


def test_local_auth_store_can_persist_user_and_role(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    _configure_local_auth(monkeypatch, tmp_path / "auth-users.json")

    client = TestClient(app)
    register_response = client.post(
        "/admin/users/register",
        json={
            "username": "rave",
            "password": "zjt20041230",
            "role": "operator",
            "display_name": "Rave",
        },
        headers={"Authorization": f"Bearer {_token('admin', 'admin')}"},
    )
    assert register_response.status_code == 200

    login_response = client.post(
        "/auth/token",
        json={"username": "rave", "password": "zjt20041230", "role": "admin"},
    )
    assert login_response.status_code == 200
    login_payload = login_response.json()["data"]
    assert login_payload["username"] == "rave"
    assert login_payload["role"] == "operator"

    stored_user = asyncio.run(get_local_user_by_username("rave"))
    assert stored_user is not None
    assert stored_user.role == "operator"

    updated_user = asyncio.run(update_local_user_role(stored_user.id, "viewer"))
    assert updated_user is not None
    assert updated_user.role == "viewer"


def test_change_password_updates_admin_credentials_without_env_bypass(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    _configure_local_auth(
        monkeypatch,
        tmp_path / "admin-auth-users.json",
        admin_username="unit_admin",
        admin_password="admin123",
    )

    client = TestClient(app)
    login_response = client.post(
        "/auth/token",
        json={"username": "unit_admin", "password": "admin123", "role": "admin"},
    )
    assert login_response.status_code == 200
    tokens = login_response.json()["data"]

    change_response = client.post(
        "/auth/change-password",
        json={"current_password": "admin123", "new_password": "Admin45678"},
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert change_response.status_code == 200
    assert change_response.json()["data"]["username"] == "unit_admin"

    old_login_response = client.post(
        "/auth/token",
        json={"username": "unit_admin", "password": "admin123", "role": "admin"},
    )
    assert old_login_response.status_code == 401

    new_login_response = client.post(
        "/auth/token",
        json={"username": "unit_admin", "password": "Admin45678", "role": "admin"},
    )
    assert new_login_response.status_code == 200
