from __future__ import annotations

import asyncio

import pandas as pd

from backend.core import CleaningOrchestrator, MetaAgent


def test_meta_agent_loads_workflow() -> None:
    meta = MetaAgent()
    workflow = meta.load_workflow("default_clean_flow", refresh=True)
    assert workflow.entry_point == "profiler"
    assert "evolver" in workflow.node_names


def test_orchestrator_runs_smoke_workflow() -> None:
    meta = MetaAgent()
    orchestrator = CleaningOrchestrator(meta_agent=meta)
    df = pd.DataFrame(
        [
            {"email": "a@example.com", "phone": "13800000001", "name": "Alice"},
            {"email": "a@example.com", "phone": "13800000001", "name": " Alice "},
        ]
    )

    state = asyncio.run(
        orchestrator.run(
            task_id="smoke-test",
            dataframe=df,
            workflow_name="default_clean_flow",
            dataset_id="smoke_dataset",
        )
    )
    assert [item["node"] for item in state["node_history"]] == [
        "profiler",
        "rule_caller",
        "sanitizer",
        "validator",
        "evolver",
    ]
    assert state["quality_report"]["overall_score"] > 0
