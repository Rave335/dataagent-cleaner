"""LangGraph 清洁工作流程状态."""

from __future__ import annotations

from typing import Any, TypedDict

import pandas as pd


class CleaningGraphState(TypedDict, total=False):
    task_id: str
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
) -> CleaningGraphState:
    return {
        "task_id": task_id,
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


def append_error(state: CleaningGraphState, node: str, error: str) -> None:
    state.setdefault("errors", []).append({"node": node, "error": error})
