from __future__ import annotations

from fastapi.testclient import TestClient

from backend.api.main import app
from backend.common.security import create_access_token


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
    client = TestClient(app)
    response = client.post(
        "/auth/token",
        json={"username": "admin", "password": "admin123", "role": "admin"},
    )
    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["access_token"]
    assert payload["refresh_token"]


def test_refresh_and_logout_flow() -> None:
    client = TestClient(app)
    login_response = client.post(
        "/auth/token",
        json={"username": "admin", "password": "admin123", "role": "admin"},
    )
    assert login_response.status_code == 200
    tokens = login_response.json()["data"]

    refresh_response = client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refresh_response.status_code == 200
    refreshed = refresh_response.json()["data"]
    assert refreshed["access_token"]
    assert refreshed["refresh_token"]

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
