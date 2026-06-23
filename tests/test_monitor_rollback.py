from __future__ import annotations

from fastapi.testclient import TestClient

from backend.api.main import app
from backend.common.security import create_access_token


def _token(role: str, username: str, user_id: str) -> str:
    return create_access_token(
        f"{username}-sub",
        extra_claims={
            "username": username,
            "role": role,
            "user_id": user_id,
        },
    )


def test_viewer_cannot_call_rollback() -> None:
    client = TestClient(app)
    response = client.post(
        "/monitor/rollback",
        json={"table_name": "demo_table", "namespace": "default"},
        headers={"Authorization": f"Bearer {_token('viewer', 'viewer', '00000000-0000-0000-0000-000000000010')}"},
    )
    assert response.status_code == 403


def test_operator_can_reach_rollback_endpoint() -> None:
    client = TestClient(app)
    response = client.post(
        "/monitor/rollback",
        json={"table_name": "demo_table", "namespace": "default"},
        headers={"Authorization": f"Bearer {_token('operator', 'operator', '00000000-0000-0000-0000-000000000011')}"},
    )
    assert response.status_code in {200, 400}
