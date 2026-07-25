from __future__ import annotations

import asyncio

import pandas as pd

from backend.core import CleaningOrchestrator, MetaAgent
from backend.data_engine.rule_engine import RuleEngine


def _completed_nodes(state: dict) -> list[str]:
    return [
        str(item.get("node"))
        for item in state.get("node_history", [])
        if str(item.get("status") or "").lower() in {"success", "completed", "skipped"}
    ]


def test_meta_agent_loads_workflow() -> None:
    meta = MetaAgent()
    workflow = meta.load_workflow("default_clean_flow", refresh=True)

    assert workflow.entry_point == "profiler"
    assert [node.name for node in workflow.topology] == [
        "profiler",
        "rule_caller",
        "sanitizer",
        "validator",
        "semantic_caller",
        "evolver",
    ]
    assert workflow.semantic_policy.insert_after == "sanitizer"
    assert "evolver" in workflow.node_names


def test_orchestrator_runs_smoke_workflow() -> None:
    meta = MetaAgent()
    orchestrator = CleaningOrchestrator(meta_agent=meta, enable_knowledge_writeback=False)
    df = pd.DataFrame(
        [
            {"email": "a@example.com", "phone": "13800000001", "name": "Alice", "id_card": "110101199001011234"},
            {"email": "a@example.com", "phone": "13800000001", "name": " Alice ", "id_card": "110101199001011234"},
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

    assert _completed_nodes(state) == [
        "profiler",
        "rule_caller",
        "sanitizer",
        "validator",
        "evolver",
    ]
    assert state["quality_report"]["overall_score"] > 0


def test_rule_validation_happens_before_sanitization() -> None:
    meta = MetaAgent()
    orchestrator = CleaningOrchestrator(meta_agent=meta, enable_knowledge_writeback=False)
    df = pd.DataFrame(
        [
            {
                "email": "alice@example.com",
                "phone": "13800000001",
                "name": " Alice ",
                "id_card": "110101199001011234",
            },
            {
                "email": "alice@example.com",
                "phone": "13800000001",
                "name": "Alice",
                "id_card": "110101199001011234",
            },
            {
                "email": "bad-email",
                "phone": "13900000002",
                "name": "Bob",
                "id_card": "110101199001011235",
            },
        ]
    )

    state = asyncio.run(
        orchestrator.run(
            task_id="smoke-order-test",
            dataframe=df,
            workflow_name="default_clean_flow",
            dataset_id="smoke_dataset",
            sanitizer_strategy="hash",
        )
    )

    cleaned_df = state["dataframe"]
    sanitizer_result = state.get("sanitizer_result", {})
    sanitizer_columns = [item["column"] for item in sanitizer_result.get("report", [])]

    assert cleaned_df is not None
    assert len(cleaned_df) == 2
    assert "email_invalid" in cleaned_df.columns
    assert int(cleaned_df["email_invalid"].sum()) == 1
    assert sanitizer_result.get("strategy") == "hash"
    assert sanitizer_result.get("detected_columns") == {}
    assert sanitizer_columns == []
    assert cleaned_df["email"].tolist() == ["alice@example.com", "bad-email"]
    assert cleaned_df["phone"].tolist() == ["+8613800000001", "+8613900000002"]
    assert cleaned_df["id_card"].astype(str).str.len().eq(64).all()



def test_rule_engine_skips_missing_optional_columns() -> None:
    engine = RuleEngine()
    df = pd.DataFrame(
        [
            {"name": "Alice", "email": "alice@example.com"},
            {"name": "Alice", "email": "alice@example.com"},
        ]
    )

    result = engine.execute(df, workflow="default_clean_flow")
    results = {item.name: item for item in result.results}

    assert not result.has_errors
    assert results["normalize_phone_number"].details["skipped"] is True
    assert results["deduplicate_by_business_key"].details["subset"] == ["email"]
    assert results["deduplicate_by_business_key"].details["missing_columns"] == ["phone"]


def test_standardize_date_supports_common_formats() -> None:
    engine = RuleEngine()
    df = pd.DataFrame(
        {
            "created_at": [
                "2026/01/05",
                "2026-1-6",
                "1/7/2026",
                "2026年01月08日",
                "20260109",
                "2026-13-40",
                None,
            ]
        }
    )

    result = engine.execute(
        df,
        rules=[
            {
                "name": "normalize_created_date",
                "action": "standardize_date",
                "params": {
                    "columns": ["created_at"],
                    "format": "%Y-%m-%d",
                    "input_formats": [
                        "%Y-%m-%d",
                        "%Y/%m/%d",
                        "%m/%d/%Y",
                        "%Y年%m月%d日",
                        "%Y.%m.%d",
                        "%Y%m%d",
                    ],
                },
            }
        ],
    )

    normalized = result.dataframe["created_at"].tolist()
    assert normalized[:5] == [
        "2026-01-05",
        "2026-01-06",
        "2026-01-07",
        "2026-01-08",
        "2026-01-09",
    ]
    assert pd.isna(normalized[5])
    assert pd.isna(normalized[6])
