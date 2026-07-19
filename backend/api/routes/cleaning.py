"""Cleaning task API routes."""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import APIRouter, BackgroundTasks, Body, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import FileResponse

from backend.agents import AgentContext, PlanningAgent
from backend.api.auth import AuthenticatedUser, require_permission
from backend.api.dependencies import get_db_session, is_db_temporarily_unavailable, mark_db_unavailable
from backend.core.rule_compiler import RuleCompiler
from backend.models.db_models import TaskStatus
from backend.models.schemas import (
    ApiResponse,
    CleaningConversationMessage,
    CleaningPlanRead,
    CleaningPlanResponse,
    CleaningTaskCreate,
    CleaningTaskRead,
    CleaningTaskSummary,
    UploadPreviewRead,
)
from backend.models.service import (
    create_cleaning_task,
    create_data_source,
    get_cleaning_task,
    list_cleaning_tasks,
    update_cleaning_task_status,
)
from backend.tasks.cleaning_tasks import run_cleaning_workflow

class ConfirmRulesRequest(BaseModel):
    task_id: str = Field(..., min_length=1)
    confirmed_rules: list[dict[str, Any]] = Field(default_factory=list)
    workflow_name: str = Field("default_clean_flow")
    output_format: str | None = Field(default=None)


class ConfirmRulesResponse(BaseModel):
    task_id: str
    yaml_path: str
    rules_count: int
    confirmed_rules: list[dict[str, Any]]


router = APIRouter(prefix="/cleaning", tags=["cleaning"])


def _inputs_dir() -> Path:
    path = Path(os.getenv("CLEANING_INPUT_DIR", "E:/DataAgent/runtime/inputs"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def _preview_dir() -> Path:
    path = Path(os.getenv("CLEANING_PREVIEW_DIR", "E:/DataAgent/runtime/previews"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def _output_dir() -> Path:
    path = Path(os.getenv("CLEANING_OUTPUT_DIR", "E:/DataAgent/runtime/outputs"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def _guess_media_type(suffix: str) -> str:
    mapping = {
        ".parquet": "application/vnd.apache.parquet",
        ".csv": "text/csv",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".xls": "application/vnd.ms-excel",
        ".json": "application/json",
    }
    return mapping.get(suffix.lower(), "application/octet-stream")


def _detect_file_type(file_name: str | None) -> str:
    suffix = Path(file_name or "input.csv").suffix.lower()
    return suffix.lstrip(".") or "csv"


def _read_dataframe_from_bytes(content: bytes, file_type: str) -> pd.DataFrame:
    if file_type == "csv":
        return pd.read_csv(pd.io.common.BytesIO(content))
    if file_type in {"xlsx", "xls", "excel"}:
        return pd.read_excel(pd.io.common.BytesIO(content))
    if file_type == "json":
        return pd.read_json(pd.io.common.BytesIO(content))
    if file_type == "parquet":
        return pd.read_parquet(pd.io.common.BytesIO(content))
    raise HTTPException(status_code=400, detail=f"不支持的预览文件类型：{file_type}")


def _source_type_for_file_type(file_type: str) -> str:
    normalized = file_type.lower()
    if normalized == "csv":
        return "csv"
    if normalized in {"xlsx", "xls", "excel"}:
        return "excel"
    if normalized == "parquet":
        return "parquet"
    return "api"


def _normalize_output_format(output_format: str | None) -> str:
    normalized = str(output_format or "parquet").strip().lower()
    if normalized in {"excel", "xls"}:
        return "xlsx"
    if normalized in {"csv", "json", "parquet", "xlsx"}:
        return normalized
    return "parquet"


def _build_output_path(task_id: str, output_format: str | None) -> str:
    extension = _normalize_output_format(output_format)
    return str(_output_dir() / f"{task_id}.{extension}")


def _parse_messages_json(messages_json: str | None) -> list[dict[str, str]]:
    if not messages_json:
        return []
    try:
        payload = json.loads(messages_json)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"消息参数 messages_json 无效：{exc}") from exc
    if not isinstance(payload, list):
        raise HTTPException(status_code=400, detail="messages_json must be a JSON array")

    messages: list[dict[str, str]] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        try:
            parsed = CleaningConversationMessage.model_validate(item)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"对话消息格式无效：{exc}") from exc
        messages.append(parsed.model_dump())
    return messages


def _enrich_rule_suggestions(suggestions: list[dict[str, Any]], columns: list[str]) -> list[dict[str, Any]]:
    """Add params_template and enabled flag to each suggestion for frontend rendering."""
    action_param_defaults: dict[str, dict[str, Any]] = {
        "remove_duplicates": {"subset": [], "keep": "first"},
        "deduplicate": {"subset": [], "keep": "first"},
        "fill_null": {"columns": [], "value": ""},
        "fillna": {"columns": [], "value": ""},
        "trim_whitespace": {"columns": []},
        "standardize_date": {"columns": [], "format": "%Y-%m-%d"},
        "datetime_format": {"columns": [], "format": "%Y-%m-%d"},
        "normalize_phone": {"column": "", "country_code": "+86"},
        "mask_pii": {"columns": [], "method": "hash"},
        "validate_regex": {"column": "", "pattern": ""},
        "cast_type": {"column": "", "dtype": ""},
        "drop_rows": {"condition": ""},
    }
    enriched: list[dict[str, Any]] = []
    for suggestion in suggestions:
        rule_type = str(suggestion.get("rule_type") or "").strip().lower()
        if not rule_type:
            continue
        target = suggestion.get("target_columns") or suggestion.get("target_columns_") or []
        if isinstance(target, str):
            target = [target]
        params = dict(suggestion.get("params_template") or suggestion.get("params") or {})
        if not params and rule_type in action_param_defaults:
            params = dict(action_param_defaults[rule_type])
        if not params.get("columns") and not params.get("column") and target:
            params["columns"] = target
        if not params.get("subset") and rule_type in ("remove_duplicates", "deduplicate"):
            params["subset"] = target or columns[:3]
        enriched.append({
            **suggestion,
            "enabled": suggestion.get("enabled", True),
            "target_columns": target,
            "params_template": params,
            "editable": True,
        })
    return enriched


def _parse_assistant_plan_json(assistant_plan_json: str | None) -> dict[str, Any] | None:
    if not assistant_plan_json:
        return None
    try:
        payload = json.loads(assistant_plan_json)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"助手计划 assistant_plan_json 无效：{exc}") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="assistant_plan_json must be a JSON object")
    return payload


def _write_preview_record(payload: dict[str, Any]) -> Path:
    preview_path = _preview_dir() / f"{payload['preview_id']}.json"
    preview_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return preview_path


def _load_preview_record(preview_id: str) -> dict[str, Any]:
    preview_path = _preview_dir() / f"{preview_id}.json"
    if not preview_path.exists():
        raise HTTPException(status_code=404, detail="Preview not found")
    return json.loads(preview_path.read_text(encoding="utf-8"))


@router.post("/plan", response_model=ApiResponse)
async def plan_cleaning(
    user_goal: str = Form(...),
    workflow_name: str = Form("default_clean_flow"),
    output_format: str | None = Form(default=None),
    messages_json: str | None = Form(default=None),
    file: UploadFile | None = File(default=None),
    user: AuthenticatedUser = Depends(require_permission("cleaning:execute")),
) -> ApiResponse:
    del user
    messages = _parse_messages_json(messages_json)

    file_name = file.filename if file is not None else None
    file_type: str | None = None
    columns: list[str] = []
    sample_rows: list[dict[str, Any]] = []
    row_count: int | None = None

    if file is not None:
        file_type = _detect_file_type(file.filename)
        content = await file.read()
        dataframe = _read_dataframe_from_bytes(content, file_type)
        columns = list(dataframe.columns)
        sample_rows = dataframe.head(20).to_dict(orient="records")
        row_count = int(len(dataframe))

    planner = PlanningAgent()
    context = AgentContext(task_id=f"plan:{uuid.uuid4()}", workflow_name=workflow_name)
    result = await planner.run(
        payload={
            "user_goal": user_goal,
            "workflow_name": workflow_name,
            "output_format": output_format,
            "messages": messages,
            "file_name": file_name,
            "file_type": file_type,
            "columns": columns,
            "sample_rows": sample_rows,
            "row_count": row_count,
        },
        context=context,
    )
    if not result.ok:
        raise HTTPException(status_code=500, detail=result.error or "规划智能体执行失败")

    response_payload = {
        "assistant_message": result.output["assistant_message"],
        "plan": CleaningPlanRead.model_validate(result.output["plan"]),
        "file_name": file_name,
        "file_type": file_type,
        "columns": columns,
        "sample_rows": sample_rows,
        "row_count": row_count,
        "knowledge_context": result.output.get("knowledge_context"),
    }
    plan_dict = response_payload["plan"]
    enriched_rules = _enrich_rule_suggestions(list(plan_dict.rule_suggestions), columns)
    enriched_plan = CleaningPlanRead.model_validate({**plan_dict.model_dump(), "rule_suggestions": enriched_rules})
    response_payload["plan"] = enriched_plan
    return ApiResponse(data=CleaningPlanResponse.model_validate(response_payload))


@router.post("/submit", response_model=ApiResponse)
async def submit_cleaning_task(
    background_tasks: BackgroundTasks,
    payload: CleaningTaskCreate = Body(...),
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("cleaning:execute")),
) -> ApiResponse:
    del user
    if is_db_temporarily_unavailable():
        raise HTTPException(status_code=503, detail="数据库暂时不可用")
    task = await create_cleaning_task(
        db,
        data_source_id=payload.data_source_id,
        workflow_name=payload.workflow_name,
        input_config=payload.input_config,
        rule_overrides=payload.rule_overrides,
        status=TaskStatus.PENDING,
    )
    if background_tasks is not None:
        background_tasks.add_task(
            run_cleaning_workflow,
            str(task.id),
            None,
            None,
            None,
            None,
            payload.workflow_name,
            str(payload.data_source_id),
            True,
        )
    return ApiResponse(
        data={
            "task_id": str(task.id),
            "workflow_name": payload.workflow_name,
            "data_source_id": str(payload.data_source_id),
            "status": task.status.value,
        }
    )


@router.post("/upload", response_model=ApiResponse)
async def upload_and_clean(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    workflow_name: str = Form("default_clean_flow"),
    output_format: str = Form("parquet"),
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("cleaning:execute")),
) -> ApiResponse:
    del user
    file_type = _detect_file_type(file.filename)
    input_path = _inputs_dir() / f"{uuid.uuid4()}_{file.filename or 'input.csv'}"
    content = await file.read()
    input_path.write_bytes(content)

    source_type = _source_type_for_file_type(file_type or "csv")
    task_id = str(uuid.uuid4())
    data_source_id: str | None = None
    persist = False

    try:
        data_source = await create_data_source(
            db,
            name=f"upload:{file.filename or 'input.csv'}",
            source_type=source_type,
            connection_info={"path": str(input_path), "file_name": file.filename, "file_type": file_type},
            description="Uploaded file data source.",
        )
        data_source_id = str(data_source.id)
        task = await create_cleaning_task(
            db,
            data_source_id=data_source.id,
            workflow_name=workflow_name,
            input_config={"input_path": str(input_path), "file_name": file.filename, "file_type": file_type, "output_format": output_format},
            status=TaskStatus.PENDING,
        )
        task_id = str(task.id)
        persist = True
    except Exception:
        persist = False

    if persist:
        background_tasks.add_task(
            run_cleaning_workflow,
            task_id,
            None,
            str(input_path),
            _build_output_path(task_id, output_format),
            file_type,
            workflow_name,
            str(data_source_id),
            True,
            output_format,
        )
        return ApiResponse(
            data={
                "task_id": task_id,
                "workflow_name": workflow_name,
                "data_source_id": data_source_id,
                "status": TaskStatus.PENDING.value,
                "file_name": file.filename,
            }
        )

    result = await run_cleaning_workflow(
        task_id=task_id,
        input_path=str(input_path),
        output_path=_build_output_path(task_id, output_format),
        file_type=file_type,
        workflow_name=workflow_name,
        persist_state=False,
        output_format=output_format,
    )
    return ApiResponse(
        data={
            "task_id": task_id,
            "workflow_name": workflow_name,
            "status": "completed",
            "file_name": file.filename,
            "quality_report": result.get("quality_report"),
        }
    )


@router.post("/preview", response_model=ApiResponse)
async def preview_cleaning(
    workflow_name: str = Form("default_clean_flow"),
    output_format: str = Form("parquet"),
    assistant_plan_json: str | None = Form(default=None),
    file: UploadFile = File(...),
    user: AuthenticatedUser = Depends(require_permission("cleaning:execute")),
) -> ApiResponse:
    del user
    file_type = _detect_file_type(file.filename)
    content = await file.read()
    dataframe = _read_dataframe_from_bytes(content, file_type)
    normalized_output_format = _normalize_output_format(output_format)
    assistant_plan = _parse_assistant_plan_json(assistant_plan_json)

    preview_id = str(uuid.uuid4())
    task_id = str(uuid.uuid4())
    input_path = _inputs_dir() / f"{preview_id}_{file.filename or 'input.csv'}"
    input_path.write_bytes(content)
    output_path = _build_output_path(task_id, normalized_output_format)

    result = await run_cleaning_workflow(
        task_id=task_id,
        dataframe=dataframe.copy(),
        input_path=str(input_path),
        output_path=output_path,
        file_type=file_type,
        workflow_name=workflow_name,
        persist_state=False,
        output_format=normalized_output_format,
    )

    preview_payload = {
        "preview_id": preview_id,
        "task_id": task_id,
        "workflow_name": workflow_name,
        "output_format": normalized_output_format,
        "file_name": file.filename or "input.csv",
        "file_type": file_type,
        "input_path": str(input_path),
        "sample_rows": dataframe.head(20).to_dict(orient="records"),
        "columns": list(dataframe.columns),
        "total_rows": int(len(dataframe)),
        "estimated_output_path": result.get("output_path"),
        "assistant_plan": assistant_plan,
        "preview_summary": {
            "quality_report": result.get("quality_report"),
            "node_history": result.get("node_history", []),
            "errors": result.get("errors", []),
            "execution_engine": result.get("execution_engine"),
        },
    }
    _write_preview_record(preview_payload)
    return ApiResponse(data=UploadPreviewRead.model_validate(preview_payload))


@router.get("/preview/{preview_id}", response_model=ApiResponse)
async def get_preview(
    preview_id: str,
    user: AuthenticatedUser = Depends(require_permission("cleaning:read")),
) -> ApiResponse:
    del user
    preview_payload = _load_preview_record(preview_id)
    return ApiResponse(data=UploadPreviewRead.model_validate(preview_payload))


@router.post("/confirm-rules", response_model=ApiResponse)
async def confirm_rules(
    payload: ConfirmRulesRequest = Body(...),
    user: AuthenticatedUser = Depends(require_permission("cleaning:execute")),
) -> ApiResponse:
    del user
    compiler = RuleCompiler()
    rules, yaml_path = compiler.compile_and_persist(
        suggestions=payload.confirmed_rules,
        task_id=payload.task_id,
    )
    return ApiResponse(data=ConfirmRulesResponse(
        task_id=payload.task_id,
        yaml_path=str(yaml_path),
        rules_count=len(rules),
        confirmed_rules=rules,
    ).model_dump())


@router.post("/preview-with-rules", response_model=ApiResponse)
async def preview_with_confirmed_rules(
    workflow_name: str = Form("default_clean_flow"),
    output_format: str = Form("parquet"),
    confirmed_rules_json: str = Form(default="[]"),
    file: UploadFile = File(...),
    user: AuthenticatedUser = Depends(require_permission("cleaning:execute")),
) -> ApiResponse:
    """Preview cleaning results using user-confirmed rules instead of default YAML rules."""
    del user
    file_type = _detect_file_type(file.filename)
    content = await file.read()
    dataframe = _read_dataframe_from_bytes(content, file_type)
    normalized_output_format = _normalize_output_format(output_format)

    try:
        confirmed_rules = json.loads(confirmed_rules_json)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"confirmed_rules_json 无效：{exc}") from exc
    if not isinstance(confirmed_rules, list):
        raise HTTPException(status_code=400, detail="confirmed_rules_json must be a JSON array")

    preview_id = str(uuid.uuid4())
    task_id = str(uuid.uuid4())
    input_path = _inputs_dir() / f"{preview_id}_{file.filename or 'input.csv'}"
    input_path.write_bytes(content)
    output_path = _build_output_path(task_id, normalized_output_format)

    if confirmed_rules:
        compiler = RuleCompiler()
        compiled_rules, yaml_path = compiler.compile_and_persist(
            suggestions=confirmed_rules,
            task_id=task_id,
        )
    else:
        compiled_rules = []
        yaml_path = None

    result = await run_cleaning_workflow(
        task_id=task_id,
        dataframe=dataframe.copy(),
        input_path=str(input_path),
        output_path=output_path,
        file_type=file_type,
        workflow_name=workflow_name,
        persist_state=False,
        output_format=normalized_output_format,
        confirmed_rules=compiled_rules if compiled_rules else None,
    )

    preview_payload = {
        "preview_id": preview_id,
        "task_id": task_id,
        "workflow_name": workflow_name,
        "output_format": normalized_output_format,
        "file_name": file.filename or "input.csv",
        "file_type": file_type,
        "input_path": str(input_path),
        "sample_rows": dataframe.head(20).to_dict(orient="records"),
        "columns": list(dataframe.columns),
        "total_rows": int(len(dataframe)),
        "estimated_output_path": result.get("output_path"),
        "confirmed_rules": confirmed_rules,
        "compiled_rules_path": str(yaml_path) if yaml_path else None,
        "rules_count": len(compiled_rules),
        "preview_summary": {
            "quality_report": result.get("quality_report"),
            "node_history": result.get("node_history", []),
            "errors": result.get("errors", []),
            "execution_engine": result.get("execution_engine"),
        },
    }
    _write_preview_record(preview_payload)
    return ApiResponse(data=UploadPreviewRead.model_validate(preview_payload))


@router.post("/confirm/{preview_id}", response_model=ApiResponse)
async def confirm_preview_and_clean(
    preview_id: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("cleaning:execute")),
) -> ApiResponse:
    del user
    if is_db_temporarily_unavailable():
        raise HTTPException(status_code=503, detail="数据库暂时不可用")
    preview_payload = _load_preview_record(preview_id)
    input_path = Path(str(preview_payload.get("input_path") or ""))
    if not input_path.exists():
        raise HTTPException(status_code=404, detail="Preview input file not found")

    preview_task_id = preview_payload["task_id"]
    resolved_task_id = preview_task_id
    persist_state = True
    persistence_mode = "database"

    try:
        task_uuid = uuid.UUID(preview_task_id)
        task = await get_cleaning_task(db, task_uuid)
        if task is None:
            data_source = await create_data_source(
                db,
                name=f"upload:{preview_payload['file_name']}",
                source_type=_source_type_for_file_type(preview_payload["file_type"]),
                connection_info={
                    "path": str(input_path),
                    "file_name": preview_payload["file_name"],
                    "file_type": preview_payload["file_type"],
                    "preview_id": preview_id,
                    "origin": "uploaded_preview",
                },
                description="Temporary uploaded file data source created from cleaning preview.",
            )
            task = await create_cleaning_task(
                db,
                data_source_id=data_source.id,
                workflow_name=preview_payload["workflow_name"],
                input_config={
                    "preview_id": preview_id,
                    "input_path": str(input_path),
                    "file_name": preview_payload["file_name"],
                    "file_type": preview_payload["file_type"],
                    "output_format": preview_payload.get("output_format", "parquet"),
                    "assistant_plan": preview_payload.get("assistant_plan"),
                    "preview_confirmed": True,
                },
                status=TaskStatus.PENDING,
            )
        else:
            await update_cleaning_task_status(db, task_id=task.id, status=TaskStatus.PENDING)
        resolved_task_id = str(task.id)
    except Exception:
        persist_state = False
        persistence_mode = "ephemeral"
        resolved_task_id = str(uuid.uuid4())

    if background_tasks is not None:
        background_tasks.add_task(
            run_cleaning_workflow,
            resolved_task_id,
            None,
            str(input_path),
            _build_output_path(resolved_task_id, str(preview_payload.get("output_format") or "parquet")),
            preview_payload["file_type"],
            preview_payload["workflow_name"],
            None,
            persist_state,
            str(preview_payload.get("output_format") or "parquet"),
        )
    return ApiResponse(
        data={
            "preview_id": preview_id,
            "task_id": resolved_task_id,
            "status": TaskStatus.PENDING.value,
            "workflow_name": preview_payload["workflow_name"],
            "output_format": preview_payload.get("output_format", "parquet"),
            "input_path": str(input_path),
            "persistence_mode": persistence_mode,
        }
    )


@router.get("", response_model=ApiResponse)
async def list_tasks(
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("cleaning:read")),
) -> ApiResponse:
    del user
    if is_db_temporarily_unavailable():
        raise HTTPException(status_code=503, detail="数据库暂时不可用")
    try:
        tasks = await list_cleaning_tasks(db)
    except Exception as exc:
        mark_db_unavailable(exc, "Cleaning task listing failed")
        raise HTTPException(status_code=503, detail="数据库暂时不可用") from exc
    return ApiResponse(data=[CleaningTaskSummary.model_validate(item) for item in tasks])


@router.get("/{task_id}/download")
async def download_output_file(
    task_id: str,
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("cleaning:read")),
):
    del user
    if is_db_temporarily_unavailable():
        raise HTTPException(status_code=503, detail="数据库暂时不可用")

    task = await get_cleaning_task(db, uuid.UUID(task_id))
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")

    agent_topology = task.agent_topology or {}
    output_path = agent_topology.get("output_path")
    if not output_path:
        raise HTTPException(status_code=404, detail="Output file not available for this task")

    path = Path(output_path)
    if not path.exists() or not path.is_file():
        raise HTTPException(status_code=404, detail="Output file not found on disk")

    return FileResponse(
        path=str(path),
        media_type=_guess_media_type(path.suffix),
        filename=path.name,
    )


@router.get("/{task_id}", response_model=ApiResponse)
async def get_task(
    task_id: str,
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("cleaning:read")),
) -> ApiResponse:
    del user
    if is_db_temporarily_unavailable():
        raise HTTPException(status_code=503, detail="数据库暂时不可用")
    task = await get_cleaning_task(db, uuid.UUID(task_id))
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return ApiResponse(data=CleaningTaskRead.model_validate(task))
