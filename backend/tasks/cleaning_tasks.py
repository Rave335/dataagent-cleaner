"""Cleaning task entrypoints for direct calls and Celery workers."""

from __future__ import annotations

import asyncio
import os
import uuid
from pathlib import Path
from typing import Any

import pandas as pd

from backend.api.dependencies import AsyncSessionLocal
from backend.common.logger import get_logger
from backend.core import CleaningOrchestrator
from backend.core.meta_agent import MetaAgent
from backend.data_engine import PandasProcessor, SparkProcessor
from backend.models.db_models import DataSourceType, TaskStatus
from backend.models.service import create_data_source, create_quality_report, update_cleaning_task_status
from backend.tasks.celery_app import celery_app

logger = get_logger("tasks.cleaning_tasks")


def _fail_on_persistence_error() -> bool:
    return os.getenv("FAIL_ON_TASK_PERSISTENCE_ERROR", "true").lower() == "true"


def _normalize_output_format(output_format: str | None) -> str:
    normalized = str(output_format or "parquet").strip().lower()
    if normalized in {"excel", "xls"}:
        return "xlsx"
    if normalized in {"csv", "json", "parquet", "xlsx"}:
        return normalized
    return "parquet"


def _default_output_path(task_id: str, output_format: str | None = None) -> str:
    base_dir = Path(os.getenv("CLEANING_OUTPUT_DIR", "E:/DataAgent/runtime/outputs"))
    base_dir.mkdir(parents=True, exist_ok=True)
    extension = _normalize_output_format(output_format)
    return str(base_dir / f"{task_id}.{extension}")


def _file_size_bytes(input_path: str | None) -> int | None:
    if not input_path:
        return None
    path = Path(input_path)
    if not path.exists() or not path.is_file():
        return None
    return path.stat().st_size


async def run_cleaning_workflow(
    task_id: str,
    dataframe: pd.DataFrame | None = None,
    input_path: str | None = None,
    output_path: str | None = None,
    file_type: str | None = None,
    workflow_name: str = "default_clean_flow",
    dataset_id: str | None = None,
    persist_state: bool = True,
    output_format: str | None = None,
    confirmed_rules: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    persistence_errors: list[str] = []
    try:
        uuid_task_id = uuid.UUID(task_id)
    except ValueError:
        uuid_task_id = None

    if persist_state and uuid_task_id is not None:
        try:
            async with AsyncSessionLocal() as session:
                await update_cleaning_task_status(session, task_id=uuid_task_id, status=TaskStatus.RUNNING)
        except Exception as exc:
            message = f"Task RUNNING persistence failed for {task_id}: {exc}"
            persistence_errors.append(message)
            logger.error(message)
            if _fail_on_persistence_error():
                raise RuntimeError(message) from exc

    meta_agent = MetaAgent()
    workflow = meta_agent.load_workflow(workflow_name)
    selected_engine = meta_agent.select_execution_engine(
        workflow,
        profile={"row_count": len(dataframe)} if isinstance(dataframe, pd.DataFrame) else None,
        file_size_bytes=_file_size_bytes(input_path),
    )

    if dataframe is None and input_path:
        reader = SparkProcessor() if selected_engine == "spark" else PandasProcessor()
        dataframe = reader.read_file(input_path, file_type=file_type)

    orchestrator = CleaningOrchestrator(meta_agent=meta_agent)
    normalized_output_format = _normalize_output_format(output_format)
    final_output_path = output_path or _default_output_path(task_id, normalized_output_format)
    state = await orchestrator.run(
        task_id=task_id,
        dataframe=dataframe,
        input_path=input_path,
        output_path=final_output_path,
        file_type=file_type,
        execution_engine=selected_engine,
        workflow_name=workflow_name,
        dataset_id=dataset_id,
        confirmed_rules=confirmed_rules,
    )

    cleaned_df = state.get("dataframe")
    original_df = state.get("original_dataframe")
    written_path: str | None = None
    if isinstance(cleaned_df, pd.DataFrame):
        writer = SparkProcessor() if state.get("execution_engine") == "spark" else PandasProcessor()
        written_path = str(writer.write_file(cleaned_df, final_output_path, file_type=normalized_output_format))

    quality_report = state.get("quality_report") or {}

    if persist_state and uuid_task_id is not None:
        try:
            async with AsyncSessionLocal() as session:
                status = TaskStatus.SUCCESS if not state.get("errors") else TaskStatus.FAILED
                agent_topology = {
                    "node_history": state.get("node_history", []),
                    "execution_engine": state.get("execution_engine") or selected_engine,
                }
                if quality_report:
                    await create_quality_report(
                        session,
                        task_id=uuid_task_id,
                        overall_score=quality_report.get("overall_score", 0.0),
                        completeness_score=quality_report.get("completeness_score"),
                        consistency_score=quality_report.get("consistency_score"),
                        accuracy_score=quality_report.get("accuracy_score"),
                        details=quality_report.get("details"),
                        rollback_recommended=quality_report.get("rollback_recommended", False),
                    )
                output_source_id: str | None = None
                if written_path and status == TaskStatus.SUCCESS:
                    output_source_type = DataSourceType(normalized_output_format) if normalized_output_format in {"csv", "parquet"} else DataSourceType.PARQUET
                    if normalized_output_format == "xlsx":
                        output_source_type = DataSourceType.EXCEL
                    output_source = await create_data_source(
                        session,
                        name=f"cleaned:{task_id}",
                        source_type=output_source_type,
                        connection_info={
                            "path": written_path,
                            "output_format": normalized_output_format,
                            "task_id": task_id,
                            "origin": "cleaning_output",
                        },
                        description=f"Cleaning output for task {task_id} ({workflow_name})",
                    )
                    output_source_id = str(output_source.id)
                    agent_topology["output_path"] = written_path
                    agent_topology["output_data_source_id"] = output_source_id
                await update_cleaning_task_status(
                    session,
                    task_id=uuid_task_id,
                    status=status,
                    total_rows=len(original_df) if isinstance(original_df, pd.DataFrame) else None,
                    cleaned_rows=len(cleaned_df) if isinstance(cleaned_df, pd.DataFrame) else None,
                    error_rows=len(state.get("errors", [])),
                    quality_score=quality_report.get("overall_score"),
                    agent_topology=agent_topology,
                )
        except Exception as exc:
            message = f"Task final persistence failed for {task_id}: {exc}"
            persistence_errors.append(message)
            logger.error(message)
            if _fail_on_persistence_error():
                raise RuntimeError(message) from exc

    return {
        "task_id": task_id,
        "workflow_name": workflow_name,
        "execution_engine": state.get("execution_engine") or selected_engine,
        "output_path": written_path,
        "row_count": len(cleaned_df) if isinstance(cleaned_df, pd.DataFrame) else None,
        "quality_report": quality_report,
        "evolver_result": state.get("evolver_result", {}),
        "node_history": state.get("node_history", []),
        "errors": state.get("errors", []),
        "persistence_errors": persistence_errors,
        "persist_state": persist_state,
        "output_format": normalized_output_format,
    }


@celery_app.task(
    name="backend.tasks.cleaning_tasks.run_cleaning_task",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=3,
)
def run_cleaning_task(
    input_path: str,
    output_path: str | None = None,
    file_type: str | None = None,
    workflow_name: str = "default_clean_flow",
    dataset_id: str | None = None,
    task_id: str | None = None,
    persist_state: bool = True,
    output_format: str | None = None,
) -> dict[str, Any]:
    resolved_task_id = task_id or str(uuid.uuid4())
    return asyncio.run(
        run_cleaning_workflow(
            task_id=resolved_task_id,
            input_path=input_path,
            output_path=output_path,
            file_type=file_type,
            workflow_name=workflow_name,
            dataset_id=dataset_id,
            persist_state=persist_state,
            output_format=output_format,
        )
    )
