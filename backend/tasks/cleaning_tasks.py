"""Cleaning task entrypoints for direct calls and Celery workers."""

from __future__ import annotations

import asyncio
import csv
import hashlib
import json
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from celery import chord

from backend.api.dependencies import AsyncSessionLocal, get_redis_client
from backend.common.logger import get_logger
from backend.common.status_labels import get_status_label
from backend.core import CleaningOrchestrator
from backend.core.meta_agent import MetaAgent
from backend.data_engine import PandasProcessor
from backend.models.db_models import DataSourceType, TaskStatus
from backend.models.service import (
    create_data_source,
    create_quality_report,
    get_cleaning_task,
    get_data_source,
    update_cleaning_task_status,
)
from backend.tasks.celery_app import celery_app

logger = get_logger("tasks.cleaning_tasks")


def _fail_on_persistence_error() -> bool:
    return os.getenv("FAIL_ON_TASK_PERSISTENCE_ERROR", "false").lower() == "true"


def _normalize_output_format(output_format: str | None) -> str:
    normalized = str(output_format or "parquet").strip().lower()
    if normalized in {"excel", "xls"}:
        return "xlsx"
    if normalized in {"csv", "json", "parquet", "xlsx", "txt", "md"}:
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


def _count_rows_fast(input_path: str, file_type: str | None = None) -> int:
    suffix = Path(input_path).suffix.lower().lstrip(".") if file_type is None else file_type
    if suffix in ("csv", "tsv", "txt"):
        delimiter = "\t" if suffix in ("tsv", "txt") else ","
        with open(input_path, "r", encoding="utf-8", errors="ignore") as fh:
            reader = csv.reader(fh, delimiter=delimiter)
            header = next(reader, None)
            if header is None:
                return 0
            return sum(1 for _ in reader)
    return 0


def _detect_type_from_path(input_path: str) -> str:
    return Path(input_path).suffix.lower().lstrip(".") or "csv"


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
    sanitizer_strategy: str | None = None,
    confirmed_rules: list[dict[str, Any]] | None = None,
    owner_user_id: str | None = None,
) -> dict[str, Any]:
    persistence_errors: list[str] = []
    try:
        uuid_task_id = uuid.UUID(task_id)
    except ValueError:
        uuid_task_id = None
    try:
        owner_uuid = uuid.UUID(owner_user_id) if owner_user_id else None
    except (TypeError, ValueError) as exc:
        raise ValueError("owner_user_id must be a valid UUID") from exc

    if persist_state and owner_uuid is None:
        if uuid_task_id is None:
            raise ValueError("owner_user_id is required when persisting a cleaning task")
        async with AsyncSessionLocal() as session:
            task = await get_cleaning_task(session, uuid_task_id)
            if task is None or task.owner_user_id is None:
                raise ValueError("persisted cleaning task does not have an owner")
            owner_uuid = task.owner_user_id
            owner_user_id = str(owner_uuid)

    if persist_state and uuid_task_id is not None:
        try:
            async with AsyncSessionLocal() as session:
                await update_cleaning_task_status(
                    session,
                    task_id=uuid_task_id,
                    owner_user_id=owner_uuid,
                    status=TaskStatus.RUNNING,
                )
        except Exception as exc:
            message = f"Task RUNNING persistence failed for {task_id}: {exc}"
            persistence_errors.append(message)
            logger.error(message)
            if _fail_on_persistence_error():
                raise RuntimeError(message) from exc

    meta_agent = MetaAgent()
    workflow = meta_agent.load_workflow(workflow_name)

    if dataframe is None and input_path:
        dataframe = PandasProcessor().read_file(input_path, file_type=file_type)

    orchestrator = CleaningOrchestrator(meta_agent=meta_agent, enable_knowledge_writeback=persist_state)
    normalized_output_format = _normalize_output_format(output_format)
    final_output_path = output_path or _default_output_path(task_id, normalized_output_format)
    state = await orchestrator.run(
        task_id=task_id,
        owner_user_id=owner_user_id,
        dataframe=dataframe,
        input_path=input_path,
        output_path=final_output_path,
        file_type=file_type,
        execution_engine="pandas",
        workflow_name=workflow_name,
        dataset_id=dataset_id,
        sanitizer_strategy=sanitizer_strategy or "none",
        confirmed_rules=confirmed_rules,
    )

    cleaned_df = state.get("dataframe")
    original_df = state.get("original_dataframe")
    written_path: str | None = None
    if isinstance(cleaned_df, pd.DataFrame):
        writer = PandasProcessor()
        extra_write_kwargs: dict[str, Any] = {}
        if normalized_output_format in ("md", "txt"):
            extra_write_kwargs["dataset_id"] = dataset_id
            extra_write_kwargs["task_id"] = task_id
            extra_write_kwargs["quality_report"] = state.get("quality_report", {})
            extra_write_kwargs["column_metadata"] = state.get("profile", {}).get("columns", {})
        written_path = str(writer.write_file(cleaned_df, final_output_path, file_type=normalized_output_format, **extra_write_kwargs))

    quality_report = state.get("quality_report") or {}

    if persist_state and uuid_task_id is not None:
        try:
            async with AsyncSessionLocal() as session:
                status = TaskStatus.SUCCESS if not state.get("errors") else TaskStatus.FAILED
                agent_topology = {
                    "node_history": state.get("node_history", []),
                    "execution_engine": state.get("execution_engine") or "pandas",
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
                        owner_user_id=owner_uuid,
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
                    owner_user_id=owner_uuid,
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

    sample_output: list[dict[str, Any]] | None = None
    if isinstance(cleaned_df, pd.DataFrame) and not cleaned_df.empty:
        sample_output = cleaned_df.head(20).fillna("").to_dict(orient="records")

    return {
        "task_id": task_id,
        "workflow_name": workflow_name,
        "execution_engine": state.get("execution_engine") or "pandas",
        "output_path": written_path,
        "row_count": len(cleaned_df) if isinstance(cleaned_df, pd.DataFrame) else None,
        "quality_report": quality_report,
        "evolver_result": state.get("evolver_result", {}),
        "node_history": [
            {
                **entry,
                "status_label": get_status_label(entry.get("status")),
            }
            for entry in state.get("node_history", [])
        ],
        "errors": state.get("errors", []),
        "persistence_errors": persistence_errors,
        "persist_state": persist_state,
        "output_format": normalized_output_format,
        "sample_output": sample_output,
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
    sanitizer_strategy: str | None = None,
    confirmed_rules: list[dict[str, Any]] | None = None,
    owner_user_id: str | None = None,
) -> dict[str, Any]:
    resolved_task_id = task_id or str(uuid.uuid4())
    resolved_output_path = output_path or _default_output_path(resolved_task_id, output_format)
    file_type_resolved = file_type or _detect_type_from_path(input_path)
    normalized_format = _normalize_output_format(output_format)

    meta_agent = MetaAgent()
    workflow = meta_agent.load_workflow(workflow_name)
    chunk_policy = meta_agent.get_chunking_policy(workflow)

    if chunk_policy["enabled"]:
        row_count = _count_rows_fast(input_path, file_type_resolved)
        if row_count == 0:
            try:
                processor = PandasProcessor()
                df = processor.read_file(input_path, file_type_resolved)
                row_count = len(df)
            except Exception:
                row_count = 0

        if row_count >= chunk_policy["threshold"]:
            logger.info(
                "Dispatching chunked cleaning: task=%s rows=%d threshold=%d chunk_size=%d",
                resolved_task_id, row_count, chunk_policy["threshold"], chunk_policy["chunk_size"],
            )
            dedup_subset = chunk_policy.get("dedup_subset") if chunk_policy.get("dedup_on_merge") else None

            return run_chunked_cleaning(
                task_id=resolved_task_id,
                owner_user_id=owner_user_id,
                input_path=input_path,
                output_path=resolved_output_path,
                file_type=file_type_resolved,
                workflow_name=workflow_name,
                chunk_size=chunk_policy["chunk_size"],
                output_format=normalized_format,
                sanitizer_strategy=sanitizer_strategy or "none",
                user_confirmed_rules=confirmed_rules,
                dedup_subset=dedup_subset,
            )

    return asyncio.run(
        run_cleaning_workflow(
            task_id=resolved_task_id,
            owner_user_id=owner_user_id,
            input_path=input_path,
            output_path=resolved_output_path,
            file_type=file_type_resolved,
            workflow_name=workflow_name,
            dataset_id=dataset_id,
            persist_state=persist_state,
            output_format=normalized_format,
            sanitizer_strategy=sanitizer_strategy or "none",
            confirmed_rules=confirmed_rules,
        )
    )


CHUNKS_DIR = Path(os.path.join(os.getenv("RUNTIME_DIR", "E:/DataAgent/runtime"), "chunks"))
CHUNK_OUTPUT_DIR = Path(os.path.join(os.getenv("RUNTIME_DIR", "E:/DataAgent/runtime"), "chunk_outputs"))


def _chunk_progress_key(parent_task_id: str) -> str:
    return f"dataagent:task:{parent_task_id}:chunks"


def _update_chunk_progress(parent_task_id: str, chunk_index: int, status: str, row_count: int = 0) -> None:
    try:
        redis_client = asyncio.run(get_redis_client())
        current: dict[str, Any] = {"status": status, "row_count": row_count}
        redis_key = _chunk_progress_key(parent_task_id)
        redis_client.hset(redis_key, str(chunk_index), json.dumps(current))
        redis_client.expire(redis_key, 86400)
    except Exception:
        pass


@celery_app.task(
    name="backend.tasks.cleaning_tasks.process_single_chunk",
    autoretry_for=(Exception,),
    retry_backoff=True,
    max_retries=2,
    soft_time_limit=600,
)
def process_single_chunk(
    parent_task_id: str,
    chunk_index: int,
    chunk_path: str,
    workflow_name: str,
    output_dir: str,
    sanitizer_strategy: str | None = None,
    confirmed_rules: list[dict[str, Any]] | None = None,
    owner_user_id: str | None = None,
) -> dict[str, Any]:
    chunk_task_id = f"{parent_task_id}_chunk_{chunk_index}"
    chunk_output_path = str(Path(output_dir) / f"chunk_{chunk_index}.parquet")

    processor = PandasProcessor()
    chunk_df = processor.read_file(chunk_path, "parquet")
    _update_chunk_progress(parent_task_id, chunk_index, "running", len(chunk_df))

    result = asyncio.run(
        run_cleaning_workflow(
            task_id=chunk_task_id,
            owner_user_id=owner_user_id,
            dataframe=chunk_df,
            output_path=chunk_output_path,
            file_type="parquet",
            workflow_name=workflow_name,
            persist_state=False,
            output_format="parquet",
            sanitizer_strategy=sanitizer_strategy or "none",
            confirmed_rules=confirmed_rules,
        )
    )

    _update_chunk_progress(parent_task_id, chunk_index, "completed", result.get("row_count", 0))

    return {
        "chunk_index": chunk_index,
        "parent_task_id": parent_task_id,
        "output_path": result.get("output_path"),
        "row_count": result.get("row_count", 0),
        "errors": len(result.get("errors", [])),
    }


@celery_app.task(
    name="backend.tasks.cleaning_tasks.merge_cleaned_chunks",
    autoretry_for=(Exception,),
    retry_backoff=True,
    max_retries=1,
)
def merge_cleaned_chunks(
    results: list[dict[str, Any]],
    parent_task_id: str,
    output_path: str,
    output_format: str,
    workflow_name: str,
    dedup_subset: list[str] | None = None,
    owner_user_id: str | None = None,
) -> dict[str, Any]:
    sorted_results = sorted(
        [r for r in results if isinstance(r, dict)],
        key=lambda r: r.get("chunk_index", 0),
    )
    ext = _normalize_output_format(output_format)
    final_path = Path(output_path)
    total_errors = sum(int(r.get("errors", 0)) for r in sorted_results)

    if ext == "md":
        return _merge_markdown_chunks(sorted_results, final_path, parent_task_id, owner_user_id, total_errors, workflow_name)
    elif ext == "txt":
        return _merge_text_chunks(sorted_results, final_path, parent_task_id, owner_user_id, total_errors, workflow_name)
    elif ext == "csv":
        return _merge_csv_chunks_streaming(sorted_results, final_path, parent_task_id, owner_user_id, total_errors, workflow_name)
    elif ext == "parquet":
        return _merge_parquet_chunks_streaming(sorted_results, final_path, parent_task_id, owner_user_id, total_errors, workflow_name)
    else:
        return _merge_generic_chunks(
            sorted_results,
            final_path,
            ext,
            parent_task_id,
            owner_user_id,
            total_errors,
            workflow_name,
            dedup_subset=dedup_subset,
        )


def _merge_markdown_chunks(
    sorted_results: list[dict[str, Any]],
    final_path: Path,
    parent_task_id: str,
    owner_user_id: str,
    total_errors: int,
    workflow_name: str,
) -> dict[str, Any]:
    total_rows = 0
    final_path.parent.mkdir(parents=True, exist_ok=True)
    with open(final_path, "w", encoding="utf-8") as out:
        out.write("# 数据集导出\n")
        out.write(f"# 任务ID: {parent_task_id}\n\n")
        for i, result_item in enumerate(sorted_results):
            chunk_path = result_item.get("output_path")
            chunk_rows = result_item.get("row_count", 0)
            total_rows += chunk_rows
            if chunk_path and Path(chunk_path).exists():
                content = Path(chunk_path).read_text(encoding="utf-8")
                out.write(f"<!-- 分块 {i + 1}/{len(sorted_results)} 行数: {chunk_rows} -->\n")
                out.write(content)
                out.write("\n")
    _finalize_merge(parent_task_id, owner_user_id, str(final_path), total_rows, total_errors, len(sorted_results), workflow_name)
    return {
        "task_id": parent_task_id,
        "output_path": str(final_path),
        "row_count": total_rows,
        "chunks": len(sorted_results),
    }


def _merge_text_chunks(
    sorted_results: list[dict[str, Any]],
    final_path: Path,
    parent_task_id: str,
    owner_user_id: str,
    total_errors: int,
    workflow_name: str,
) -> dict[str, Any]:
    total_rows = 0
    final_path.parent.mkdir(parents=True, exist_ok=True)
    with open(final_path, "w", encoding="utf-8") as out:
        for result_item in sorted_results:
            chunk_path = result_item.get("output_path")
            chunk_rows = result_item.get("row_count", 0)
            total_rows += chunk_rows
            if chunk_path and Path(chunk_path).exists():
                content = Path(chunk_path).read_text(encoding="utf-8")
                out.write(content)
                out.write("\n")
    _finalize_merge(parent_task_id, owner_user_id, str(final_path), total_rows, total_errors, len(sorted_results), workflow_name)
    return {
        "task_id": parent_task_id,
        "output_path": str(final_path),
        "row_count": total_rows,
        "chunks": len(sorted_results),
    }


def _merge_csv_chunks_streaming(
    sorted_results: list[dict[str, Any]],
    final_path: Path,
    parent_task_id: str,
    owner_user_id: str,
    total_errors: int,
    workflow_name: str,
) -> dict[str, Any]:
    final_path.parent.mkdir(parents=True, exist_ok=True)
    total_rows = 0
    with open(final_path, "w", encoding="utf-8-sig", newline="") as out:
        writer = None
        for result_item in sorted_results:
            chunk_path = result_item.get("output_path")
            if not chunk_path or not Path(chunk_path).exists():
                continue
            with open(chunk_path, "r", encoding="utf-8-sig", newline="") as f:
                reader = csv.reader(f)
                header = next(reader, None)
                if header is None:
                    continue
                if writer is None:
                    writer = csv.writer(out)
                    writer.writerow(header)
                for row in reader:
                    writer.writerow(row)
                    total_rows += 1
    _finalize_merge(parent_task_id, owner_user_id, str(final_path), total_rows, total_errors, len(sorted_results), workflow_name)
    return {"task_id": parent_task_id, "output_path": str(final_path), "row_count": total_rows}


def _merge_parquet_chunks_streaming(
    sorted_results: list[dict[str, Any]],
    final_path: Path,
    parent_task_id: str,
    owner_user_id: str,
    total_errors: int,
    workflow_name: str,
) -> dict[str, Any]:
    import pyarrow.parquet as pq
    total_rows = 0
    tables = []
    for result_item in sorted_results:
        chunk_path = result_item.get("output_path")
        if chunk_path and Path(chunk_path).exists():
            table = pq.read_table(str(chunk_path))
            tables.append(table)
            total_rows += len(table)
    if tables:
        import pyarrow as pa
        merged_table = pa.concat_tables(tables)
        final_path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(merged_table, str(final_path))
    _finalize_merge(parent_task_id, owner_user_id, str(final_path), total_rows, total_errors, len(sorted_results), workflow_name)
    return {"task_id": parent_task_id, "output_path": str(final_path), "row_count": total_rows}


def _merge_generic_chunks(
    sorted_results: list[dict[str, Any]],
    final_path: Path,
    ext: str,
    parent_task_id: str,
    owner_user_id: str,
    total_errors: int,
    workflow_name: str,
    dedup_subset: list[str] | None = None,
) -> dict[str, Any]:
    cleaned_dfs = []
    for result_item in sorted_results:
        chunk_output_path = result_item.get("output_path")
        if chunk_output_path and Path(chunk_output_path).exists():
            df = PandasProcessor().read_file(chunk_output_path, "parquet")
            cleaned_dfs.append(df)

    if not cleaned_dfs:
        raise RuntimeError("No chunks produced output")

    merged = pd.concat(cleaned_dfs, ignore_index=True)

    if dedup_subset:
        before = len(merged)
        merged = merged.drop_duplicates(subset=dedup_subset, keep="first").reset_index(drop=True)
        logger.info("Cross-chunk dedup: %d -> %d rows (removed %d duplicates)", before, len(merged), before - len(merged))

    written = str(PandasProcessor().write_file(merged, final_path, ext))
    _finalize_merge(parent_task_id, owner_user_id, written, len(merged), total_errors, len(sorted_results), workflow_name)
    return {
        "output_path": written,
        "row_count": len(merged),
        "chunks": len(sorted_results),
    }


def _finalize_merge(
    parent_task_id: str,
    owner_user_id: str,
    output_path: str,
    total_rows: int,
    total_errors: int,
    chunk_count: int,
    workflow_name: str,
) -> None:
    try:
        uuid_task_id = uuid.UUID(parent_task_id)
        owner_uuid = uuid.UUID(owner_user_id) if owner_user_id else None
    except (TypeError, ValueError):
        return

    async def _finalize() -> None:
        async with AsyncSessionLocal() as session:
            resolved_owner_user_id = owner_uuid
            if resolved_owner_user_id is None:
                task = await get_cleaning_task(session, uuid_task_id)
                if task is None or task.owner_user_id is None:
                    logger.warning("Skipping legacy chunk finalization without a task owner: %s", parent_task_id)
                    return
                resolved_owner_user_id = task.owner_user_id
            status = TaskStatus.SUCCESS if total_errors == 0 else TaskStatus.FAILED
            agent_topology = {
                "mode": "chunked",
                "chunk_count": chunk_count,
                "chunks_completed": chunk_count,
                "output_path": output_path,
                "execution_engine": "pandas",
                "workflow_name": workflow_name,
            }
            await update_cleaning_task_status(
                session,
                task_id=uuid_task_id,
                owner_user_id=resolved_owner_user_id,
                status=status,
                total_rows=total_rows,
                cleaned_rows=total_rows,
                error_rows=total_errors,
                agent_topology=agent_topology,
            )

    asyncio.run(_finalize())
    logger.info("Merged %d chunks -> %s (%d rows)", chunk_count, output_path, total_rows)


def run_chunked_cleaning(
    task_id: str,
    input_path: str,
    output_path: str,
    file_type: str,
    workflow_name: str,
    chunk_size: int,
    output_format: str,
    sanitizer_strategy: str | None = None,
    user_confirmed_rules: list[dict[str, Any]] | None = None,
    dedup_subset: list[str] | None = None,
    owner_user_id: str | None = None,
) -> dict[str, Any]:
    if not owner_user_id:
        raise ValueError("owner_user_id is required for chunked cleaning")

    processor = PandasProcessor(chunk_size=chunk_size)

    chunks_dir = CHUNKS_DIR / task_id
    chunks_dir.mkdir(parents=True, exist_ok=True)
    output_dir = CHUNK_OUTPUT_DIR / task_id
    output_dir.mkdir(parents=True, exist_ok=True)

    chunk_tasks = []
    total_rows = 0
    for i, chunk_df in enumerate(processor.read_chunks(input_path, file_type)):
        chunk_path = str(chunks_dir / f"chunk_{i}.parquet")
        processor.write_file(chunk_df, chunk_path, "parquet")
        total_rows += len(chunk_df)
        chunk_tasks.append(
            process_single_chunk.s(
                parent_task_id=task_id,
                owner_user_id=str(owner_user_id),
                chunk_index=i,
                chunk_path=chunk_path,
                workflow_name=workflow_name,
                output_dir=str(output_dir),
                sanitizer_strategy=sanitizer_strategy or "none",
                confirmed_rules=user_confirmed_rules,
            )
        )

    if not chunk_tasks:
        raise RuntimeError(f"No chunks generated from input: {input_path}")

    chord(chunk_tasks)(
        merge_cleaned_chunks.s(
            parent_task_id=task_id,
            owner_user_id=str(owner_user_id),
            output_path=output_path,
            output_format=output_format,
            workflow_name=workflow_name,
            dedup_subset=dedup_subset,
        )
    )

    logger.info("Chunked cleaning dispatched: task=%s chunks=%d total_rows=%d", task_id, len(chunk_tasks), total_rows)
    return {
        "task_id": task_id,
        "mode": "chunked",
        "chunks": len(chunk_tasks),
        "total_rows": total_rows,
    }


@celery_app.task(
    name="backend.tasks.cleaning_tasks.run_incremental_cleaning",
    autoretry_for=(Exception,),
    retry_backoff=True,
    max_retries=1,
)
def run_incremental_cleaning(
    input_path: str,
    dataset_id: str,
    **kwargs: Any,
) -> dict[str, Any]:
    file_hash = hashlib.sha256(Path(input_path).read_bytes()).hexdigest()
    owner_user_id = kwargs.get("owner_user_id")
    if not owner_user_id:
        raise ValueError("owner_user_id is required for incremental cleaning")
    try:
        owner_uuid = uuid.UUID(str(owner_user_id))
    except ValueError as exc:
        raise ValueError("owner_user_id must be a valid UUID") from exc

    async def _check_and_run() -> dict[str, Any]:
        async with AsyncSessionLocal() as session:
            ds = await get_data_source(
                session,
                uuid.UUID(dataset_id),
                owner_user_id=owner_uuid,
            )
            if ds and ds.connection_info.get("last_input_hash") == file_hash:
                logger.info("No changes detected for dataset %s, skipping", dataset_id)
                return {"status": "skipped", "reason": "no_changes"}
            result = await run_cleaning_workflow(
                task_id=dataset_id, input_path=input_path, **kwargs
            )
            if ds:
                ds.connection_info["last_input_hash"] = file_hash
                ds.connection_info["last_cleaned_at"] = datetime.utcnow().isoformat()
                await session.commit()
            return result

    return asyncio.run(_check_and_run())
