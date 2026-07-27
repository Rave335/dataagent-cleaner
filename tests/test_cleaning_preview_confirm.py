from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.agents.base import AgentContext
from backend.agents.planning_agent import PlanningAgent
from backend.api.routes import cleaning as cleaning_routes
from backend.api.main import app
from backend.common.security import create_access_token


def _admin_headers() -> dict[str, str]:
    token = create_access_token(
        "admin-sub",
        extra_claims={
            "username": "admin",
            "role": "admin",
            "user_id": "00000000-0000-0000-0000-000000000001",
        },
    )
    return {"Authorization": f"Bearer {token}"}


def _headers_for_user(username: str, user_id: str) -> dict[str, str]:
    token = create_access_token(
        f"{username}-sub",
        extra_claims={
            "username": username,
            "role": "admin",
            "user_id": user_id,
        },
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def cleaning_runtime_dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    input_dir = tmp_path / "inputs"
    preview_dir = tmp_path / "previews"
    output_dir = tmp_path / "outputs"
    input_dir.mkdir()
    preview_dir.mkdir()
    output_dir.mkdir()
    monkeypatch.setenv("CLEANING_INPUT_DIR", str(input_dir))
    monkeypatch.setenv("CLEANING_PREVIEW_DIR", str(preview_dir))
    monkeypatch.setenv("CLEANING_OUTPUT_DIR", str(output_dir))
    monkeypatch.setenv("DEEPSEEK_API_KEY", "")
    monkeypatch.setenv("ENABLE_REMOTE_RAG", "false")


def test_preview_get_preview_and_confirm_flow(
    cleaning_runtime_dirs: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        cleaning_routes.run_cleaning_task,
        "delay",
        lambda **_: SimpleNamespace(id="mock-celery-task"),
    )

    client = TestClient(app)
    files = {
        "file": (
            "sample.csv",
            b"name,email\nAlice,alice@example.com\nBob,bob@example.com\n",
            "text/csv",
        )
    }

    preview_response = client.post(
        "/cleaning/preview",
        data={"workflow_name": "default_clean_flow"},
        files=files,
        headers=_admin_headers(),
    )
    assert preview_response.status_code == 200
    assert preview_response.json()["message"] == "操作成功"
    preview_payload = preview_response.json()["data"]
    assert preview_payload["preview_id"]
    assert preview_payload["total_rows"] == 2
    assert preview_payload["output_format"] == "parquet"

    get_preview_response = client.get(
        f"/cleaning/preview/{preview_payload['preview_id']}",
        headers=_admin_headers(),
    )
    assert get_preview_response.status_code == 200
    assert get_preview_response.json()["data"]["preview_id"] == preview_payload["preview_id"]

    confirm_response = client.post(
        f"/cleaning/confirm/{preview_payload['preview_id']}",
        headers=_admin_headers(),
    )
    assert confirm_response.status_code == 200
    assert confirm_response.json()["message"] == "操作成功"
    confirm_payload = confirm_response.json()["data"]
    assert confirm_payload["status"] == "pending"
    assert confirm_payload["status_label"] == "待执行"
    assert confirm_payload["persistence_mode"] in {"database", "ephemeral"}
    assert confirm_payload["output_format"] == "parquet"


def test_preview_records_are_hidden_from_other_users(
    cleaning_runtime_dirs: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        cleaning_routes.run_cleaning_task,
        "delay",
        lambda **_: SimpleNamespace(id="mock-celery-task"),
    )
    owner_headers = _headers_for_user(
        "owner",
        "00000000-0000-0000-0000-000000000011",
    )
    other_headers = _headers_for_user(
        "other",
        "00000000-0000-0000-0000-000000000022",
    )
    client = TestClient(app)
    preview_response = client.post(
        "/cleaning/preview",
        data={"workflow_name": "default_clean_flow"},
        files={"file": ("tenant.csv", b"name\nAlice\n", "text/csv")},
        headers=owner_headers,
    )
    assert preview_response.status_code == 200
    preview_id = preview_response.json()["data"]["preview_id"]

    other_preview = client.get(
        f"/cleaning/preview/{preview_id}",
        headers=other_headers,
    )
    assert other_preview.status_code == 404

    other_confirm = client.post(
        f"/cleaning/confirm/{preview_id}",
        headers=other_headers,
    )
    assert other_confirm.status_code == 404


def test_cleaning_plan_endpoint_returns_assistant_plan(cleaning_runtime_dirs: None) -> None:
    client = TestClient(app)
    files = {
        "file": (
            "sample.csv",
            b"name,email\nAlice,alice@example.com\nBob,bob@example.com\n",
            "text/csv",
        )
    }

    response = client.post(
        "/cleaning/plan",
        data={
            "user_goal": "整理邮件字段并导出 CSV",
            "workflow_name": "default_clean_flow",
            "output_format": "csv",
        },
        files=files,
        headers=_admin_headers(),
    )

    assert response.status_code == 200
    assert response.json()["message"] == "操作成功"
    payload = response.json()["data"]
    assert payload["plan"]["workflow_name"] == "default_clean_flow"
    assert payload["plan"]["output_format"] == "csv"
    assert payload["plan"]["cleaning_goals"]


def test_planning_agent_uses_llm_interface(monkeypatch: pytest.MonkeyPatch, cleaning_runtime_dirs: None) -> None:
    async def fake_call_llm(self, prompt: str) -> str:
        assert "用户目标：" in prompt
        assert "整理邮件字段并导出 CSV" in prompt
        return json.dumps(
            {
                "assistant_message": "已生成方案，请确认。",
                "plan": {
                    "workflow_name": "default_clean_flow",
                    "output_format": "csv",
                    "cleaning_goals": ["去重"],
                },
            },
            ensure_ascii=False,
        )

    monkeypatch.setattr(PlanningAgent, "_call_llm", fake_call_llm)

    agent = PlanningAgent(enable_remote_rag=False)
    result = asyncio.run(
        agent.run(
            {
                "user_goal": "整理邮件字段并导出 CSV",
                "workflow_name": "default_clean_flow",
                "output_format": "csv",
                "columns": ["name", "email"],
                "sample_rows": [{"name": "Alice", "email": "alice@example.com"}],
                "row_count": 1,
            },
            context=AgentContext(task_id="plan:test"),
        )
    )

    assert result.ok
    assert result.output["assistant_message"] == "已生成方案，请确认。"
    assert result.output["plan"]["output_format"] == "csv"
