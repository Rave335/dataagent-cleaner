from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient
from pytest import MonkeyPatch

from backend.api.main import app
from backend.common.security import create_access_token, decrypt_field, encrypt_field
from backend.common.local_auth_store import get_local_user_by_username, update_local_user_role


def _token(role: str, username: str) -> str:
    return create_access_token(
        f"{username}-sub",
        extra_claims={
            "username": username,
            "role": role,
            "user_id": "00000000-0000-0000-0000-000000000001",
        },
    )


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

    revoked_sessions_response = client.get(
        "/auth/sessions",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert revoked_sessions_response.status_code == 200
    assert all(item["session_id"] != session_id for item in revoked_sessions_response.json()["data"]["items"])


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
    assert "Redis is required" in response.json()["detail"]


def test_field_encryption_stable_without_env_key(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.delenv("ENCRYPTION_KEY", raising=False)
    monkeypatch.setenv("SECRET_KEY", "0123456789abcdef0123456789abcdef")
    plaintext = "sensitive-data"
    ciphertext = encrypt_field(plaintext)
    assert ciphertext != plaintext
    assert decrypt_field(ciphertext) == plaintext


def test_local_auth_store_can_persist_user_and_role(monkeypatch: MonkeyPatch) -> None:
    store_path = "E:/DataAgent/runtime/tests/auth-users.json"
    monkeypatch.setenv("LOCAL_AUTH_STORE_PATH", str(store_path))
    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv("ADMIN_PASSWORD", "admin123")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://invalid:invalid@127.0.0.1:1/invalid")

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
