"""LangGraph 清洁工作流程状态."""

from __future__ import annotations

import json
from typing import Any, TypedDict

import pandas as pd

from backend.common.status_labels import get_status_label


class CleaningGraphState(TypedDict, total=False):
    task_id: str
    owner_user_id: str | None
    dataset_id: str | None
    workflow_name: str | None
    input_path: str | None
    output_path: str | None
    file_type: str | None
    execution_engine: str | None
    confirmed_rules: list[dict[str, Any]] | None
    original_dataframe: pd.DataFrame | None
    dataframe: pd.DataFrame | None
    profile: dict[str, Any]
    sanitizer_result: dict[str, Any]
    rule_result: dict[str, Any]
    semantic_result: dict[str, Any]
    quality_report: dict[str, Any]
    evolver_result: dict[str, Any]
    errors: list[dict[str, Any]]
    node_history: list[dict[str, Any]]


def initial_state(
    task_id: str,
    dataframe: pd.DataFrame | None = None,
    input_path: str | None = None,
    output_path: str | None = None,
    file_type: str | None = None,
    execution_engine: str | None = None,
    workflow_name: str | None = "default_clean_flow",
    dataset_id: str | None = None,
    confirmed_rules: list[dict[str, Any]] | None = None,
    owner_user_id: str | None = None,
) -> CleaningGraphState:
    return {
        "task_id": task_id,
        "owner_user_id": owner_user_id,
        "dataset_id": dataset_id,
        "workflow_name": workflow_name,
        "input_path": input_path,
        "output_path": output_path,
        "file_type": file_type,
        "execution_engine": execution_engine,
        "confirmed_rules": confirmed_rules,
        "original_dataframe": dataframe.copy(deep=True) if isinstance(dataframe, pd.DataFrame) else None,
        "dataframe": dataframe,
        "errors": [],
        "node_history": [],
    }


def append_history(state: CleaningGraphState, node: str, status: str, details: dict[str, Any] | None = None) -> None:
    state.setdefault("node_history", []).append(
        {
            "node": node,
            "status": status,
            "details": details or {},
        }
    )


def mark_node_running(state: CleaningGraphState, node: str) -> None:
    """Mark a node as 'running' before execution begins (for real-time progress)."""
    append_history(state, node, "running", {})


def append_error(state: CleaningGraphState, node: str, error: str) -> None:
    state.setdefault("errors", []).append({"node": node, "error": error})


def node_progress_key(task_id: str) -> str:
    return f"dataagent:task:{task_id}:nodes"


def derive_node_states(node_history: list[dict[str, Any]] | None) -> dict[str, dict[str, Any]]:
    nodes: dict[str, dict[str, Any]] = {}
    for entry in node_history or []:
        node_name = str(entry.get("node", "")).strip()
        if not node_name:
            continue
        details = entry.get("details", {}) or {}
        duration = details.get("duration_ms")
        hint = ""
        if duration not in (None, ""):
            hint = f"{duration}ms"
        elif details.get("skipped"):
            hint = "已跳过"
        nodes[node_name] = {
            "status": str(entry.get("status", "unknown")),
            "status_label": get_status_label(entry.get("status")),
            "hint": hint,
            "duration_ms": duration if isinstance(duration, int | float) else None,
        }
    return nodes


async def write_node_progress(task_id: str, node_history: list[dict[str, Any]]) -> None:
    """Persist current node states to Redis for real-time task list display."""
    try:
        from backend.api.dependencies import get_redis_client
        redis_client = await get_redis_client()
        nodes = derive_node_states(node_history)
        await redis_client.set(node_progress_key(task_id), json.dumps(nodes, ensure_ascii=False), ex=3600)
    except Exception:
        pass


async def read_node_progress(task_id: str) -> dict[str, dict[str, Any]] | None:
    """Read current node states from Redis."""
    try:
        from backend.api.dependencies import get_redis_client
        redis_client = await get_redis_client()
        raw = await redis_client.get(node_progress_key(task_id))
        if raw:
            nodes = json.loads(raw)
            if isinstance(nodes, dict):
                for state in nodes.values():
                    if isinstance(state, dict):
                        state["status_label"] = get_status_label(state.get("status"))
            return nodes
    except Exception:
        pass
    return None
