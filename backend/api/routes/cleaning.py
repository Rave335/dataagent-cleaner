"""Cleaning task API routes."""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import FileResponse

from backend.agents import AgentContext, OCRAgent, PlanningAgent
from backend.api.auth import AuthenticatedUser, get_authenticated_user_id, require_permission
from backend.api.dependencies import get_db_session, is_db_temporarily_unavailable, mark_db_unavailable
from backend.common.status_labels import with_status_label
from backend.core.rule_compiler import RuleCompiler
from backend.data_engine.pandas_processor import PandasProcessor
from backend.models.db_models import TaskStatus
from backend.models.service import get_data_source
from backend.tasks.cleaning_tasks import run_cleaning_task, run_cleaning_workflow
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
    delete_cleaning_task,
    get_cleaning_task,
    list_cleaning_tasks,
    update_cleaning_task_status,
)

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


SUPPORTED_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".tiff", ".tif", ".bmp", ".webp"}


def _is_image_file(file_name: str | None) -> bool:
    if not file_name:
        return False
    return Path(file_name).suffix.lower() in SUPPORTED_IMAGE_SUFFIXES


router = APIRouter(prefix="/cleaning", tags=["cleaning"])


def _scoped_runtime_dir(root: str, owner_user_id: uuid.UUID) -> Path:
    path = Path(root) / owner_user_id.hex
    path.mkdir(parents=True, exist_ok=True)
    return path


def _inputs_dir(owner_user_id: uuid.UUID) -> Path:
    return _scoped_runtime_dir(
        os.getenv("CLEANING_INPUT_DIR", "E:/DataAgent/runtime/inputs"),
        owner_user_id,
    )


def _preview_dir(owner_user_id: uuid.UUID) -> Path:
    return _scoped_runtime_dir(
        os.getenv("CLEANING_PREVIEW_DIR", "E:/DataAgent/runtime/previews"),
        owner_user_id,
    )


def _output_dir(owner_user_id: uuid.UUID) -> Path:
    return _scoped_runtime_dir(
        os.getenv("CLEANING_OUTPUT_DIR", "E:/DataAgent/runtime/outputs"),
        owner_user_id,
    )


def _guess_media_type(suffix: str) -> str:
    mapping = {
        ".parquet": "application/vnd.apache.parquet",
        ".csv": "text/csv",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".xls": "application/vnd.ms-excel",
        ".json": "application/json",
        ".txt": "text/plain",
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


async def _read_multiple_files(files: list[UploadFile]) -> tuple[pd.DataFrame, str, str]:
    """Read and merge multiple uploaded files into a single DataFrame.

    Returns (merged_dataframe, display_file_name, display_file_type).
    """
    if not files:
        raise HTTPException(status_code=400, detail="请至少上传一个文件")

    if len(files) == 1:
        content = await files[0].read()
        file_type = _detect_file_type(files[0].filename)
        df = _read_dataframe_from_bytes(content, file_type)
        return df, (files[0].filename or "input.csv"), file_type

    dfs: list[pd.DataFrame] = []
    names: list[str] = []
    detected_type = "csv"

    for f in files:
        content = await f.read()
        file_type = _detect_file_type(f.filename)
        df = _read_dataframe_from_bytes(content, file_type)
        df["_source_file"] = f.filename or "unknown"
        dfs.append(df)
        names.append(f.filename or "unknown")
        detected_type = file_type

    all_columns: list[str] = []
    for df in dfs:
        for col in df.columns:
            if col not in all_columns:
                all_columns.append(col)

    aligned = [df.reindex(columns=all_columns) for df in dfs]
    merged = pd.concat(aligned, ignore_index=True)
    display_name = ", ".join(names[:3]) + (f" 等{len(names)}个文件" if len(names) > 3 else "")
    return merged, display_name, detected_type


def _resolve_uploaded_files(files: list[UploadFile] | None, file: UploadFile | None) -> list[UploadFile]:
    resolved = list(files or [])
    if file is not None:
        resolved.append(file)
    return resolved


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
    if normalized in {"csv", "json", "parquet", "xlsx", "txt", "md"}:
        return normalized
    return "parquet"


def _build_output_path(task_id: str, output_format: str | None, owner_user_id: uuid.UUID) -> str:
    extension = _normalize_output_format(output_format)
    return str(_output_dir(owner_user_id) / f"{task_id}.{extension}")


def _parse_messages_json(messages_json: str | None) -> list[dict[str, str]]:
    if not messages_json:
        return []
    try:
        payload = json.loads(messages_json)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"消息参数 messages_json 无效：{exc}") from exc
    if not isinstance(payload, list):
        raise HTTPException(status_code=400, detail="messages_json 必须是 JSON 数组")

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
        raise HTTPException(status_code=400, detail="assistant_plan_json 必须是 JSON 对象")
    return payload


def _write_preview_record(owner_user_id: uuid.UUID, payload: dict[str, Any]) -> Path:
    preview_path = _preview_dir(owner_user_id) / f"{payload['preview_id']}.json"
    preview_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return preview_path


def _load_preview_record(owner_user_id: uuid.UUID, preview_id: str) -> dict[str, Any]:
    preview_path = _preview_dir(owner_user_id) / f"{preview_id}.json"
    if not preview_path.exists():
        raise HTTPException(status_code=404, detail="预览记录不存在")
    payload = json.loads(preview_path.read_text(encoding="utf-8"))
    if payload.get("owner_user_id") != str(owner_user_id):
        raise HTTPException(status_code=404, detail="预览记录不存在")
    return payload


@router.post("/plan", response_model=ApiResponse)
async def plan_cleaning(
    user_goal: str = Form(...),
    workflow_name: str = Form("default_clean_flow"),
    output_format: str | None = Form(default=None),
    sanitizer_strategy: str | None = Form(default=None),
    messages_json: str | None = Form(default=None),
    files: list[UploadFile] = File(default=[]),
    file: UploadFile | None = File(default=None),
    user: AuthenticatedUser = Depends(require_permission("cleaning:execute")),
) -> ApiResponse:
    owner_user_id = get_authenticated_user_id(user)
    messages = _parse_messages_json(messages_json)
    resolved_files = _resolve_uploaded_files(files, file)

    file_name: str | None = None
    file_type: str | None = None
    columns: list[str] = []
    sample_rows: list[dict[str, Any]] = []
    row_count: int | None = None

    if resolved_files:
        # If there's a single image file, handle OCR
        if len(resolved_files) == 1 and _is_image_file(resolved_files[0].filename):
            content = await resolved_files[0].read()
            file_type = "image"
            file_name = resolved_files[0].filename
            ocr_agent = OCRAgent(lang=["ch_sim", "en"], gpu=False)
            ocr_ctx = AgentContext(
                task_id=f"ocr-plan:{uuid.uuid4()}",
                owner_user_id=str(owner_user_id),
            )
            ocr_result = await ocr_agent.run(
                payload={
                    "image_bytes": content,
                    "file_suffix": Path(resolved_files[0].filename).suffix if resolved_files[0].filename else ".png",
                },
                context=ocr_ctx,
            )
            if not ocr_result.ok:
                raise HTTPException(status_code=500, detail=ocr_result.error or "OCR 识别失败")
            df_json = ocr_result.output.get("dataframe_json", "[]")
            try:
                dataframe = pd.read_json(pd.io.common.StringIO(df_json), orient="records")
            except Exception as exc:
                raise HTTPException(status_code=500, detail=f"OCR 结果解析失败：{exc}") from exc
            if dataframe.empty:
                raise HTTPException(status_code=400, detail="图片中未识别到文字内容，请确认图片包含清晰的表格或文本")
        else:
            dataframe, file_name, file_type = await _read_multiple_files(resolved_files)
        columns = list(dataframe.columns)
        sample_rows = dataframe.head(20).to_dict(orient="records")
        row_count = int(len(dataframe))

    planner = PlanningAgent()
    context = AgentContext(
        task_id=f"plan:{uuid.uuid4()}",
        workflow_name=workflow_name,
        owner_user_id=str(owner_user_id),
    )
    result = await planner.run(
        payload={
            "user_goal": user_goal,
            "workflow_name": workflow_name,
            "output_format": output_format,
            "sanitizer_strategy": sanitizer_strategy or "none",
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
    payload: CleaningTaskCreate = Body(...),
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("cleaning:execute")),
) -> ApiResponse:
    owner_user_id = get_authenticated_user_id(user)
    if is_db_temporarily_unavailable():
        raise HTTPException(status_code=503, detail="数据库暂时不可用")
    data_source = await get_data_source(db, payload.data_source_id, owner_user_id=owner_user_id)
    if data_source is None:
        raise HTTPException(status_code=404, detail="数据源不存在")

    source_config = data_source.connection_info or {}
    requested_config = payload.input_config or {}
    input_path = str(source_config.get("path") or source_config.get("input_path") or "")
    if not input_path:
        raise HTTPException(status_code=400, detail="数据源未配置可执行的输入路径")
    file_type = source_config.get("file_type") or requested_config.get("file_type")
    input_config = {
        **requested_config,
        "input_path": input_path,
        "file_type": file_type,
        "data_source_id": str(data_source.id),
    }
    task = await create_cleaning_task(
        db,
        owner_user_id=owner_user_id,
        data_source_id=payload.data_source_id,
        workflow_name=payload.workflow_name,
        input_config=input_config,
        rule_overrides=payload.rule_overrides,
        status=TaskStatus.PENDING,
    )
    output_format = input_config.get("output_format")

    celery_result = run_cleaning_task.delay(
        input_path=input_path,
        output_path=_build_output_path(str(task.id), output_format, owner_user_id),
        file_type=file_type,
        workflow_name=payload.workflow_name,
        dataset_id=str(payload.data_source_id),
        task_id=str(task.id),
        persist_state=True,
        output_format=output_format,
        owner_user_id=str(owner_user_id),
    )
    try:
        await update_cleaning_task_status(
            db,
            task_id=task.id,
            owner_user_id=owner_user_id,
            status=TaskStatus.PENDING,
            celery_task_id=celery_result.id,
        )
    except Exception:
        pass

    return ApiResponse(
        data=with_status_label({
            "task_id": str(task.id),
            "celery_task_id": celery_result.id,
            "workflow_name": payload.workflow_name,
            "data_source_id": str(payload.data_source_id),
            "status": task.status.value,
        })
    )


@router.post("/upload", response_model=ApiResponse)
async def upload_and_clean(
    files: list[UploadFile] = File(default=[]),
    file: UploadFile | None = File(default=None),
    workflow_name: str = Form("default_clean_flow"),
    output_format: str = Form("parquet"),
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("cleaning:execute")),
) -> ApiResponse:
    owner_user_id = get_authenticated_user_id(user)
    resolved_files = _resolve_uploaded_files(files, file)
    if not resolved_files:
        raise HTTPException(status_code=400, detail="请至少上传一个文件")

    # Use the first file for single-file upload, or merge multiple
    dataframe, file_name, file_type = await _read_multiple_files(resolved_files)
    input_path = _inputs_dir(owner_user_id) / f"{uuid.uuid4()}_{file_name}"
    input_path.write_bytes(dataframe.to_csv(index=False).encode("utf-8"))

    source_type = _source_type_for_file_type(file_type or "csv")
    task_id = str(uuid.uuid4())
    data_source_id: str | None = None
    persist = False

    try:
        data_source = await create_data_source(
            db,
            owner_user_id=owner_user_id,
            name=f"upload:{file_name or 'input.csv'}",
            source_type=source_type,
            connection_info={"path": str(input_path), "file_name": file_name, "file_type": file_type},
            description="Uploaded file data source.",
        )
        data_source_id = str(data_source.id)
        task = await create_cleaning_task(
            db,
            owner_user_id=owner_user_id,
            data_source_id=data_source.id,
            workflow_name=workflow_name,
            input_config={"input_path": str(input_path), "file_name": file_name, "file_type": file_type, "output_format": output_format},
            status=TaskStatus.PENDING,
        )
        task_id = str(task.id)
        persist = True
    except Exception:
        persist = False

    if persist:
        celery_result = run_cleaning_task.delay(
            input_path=str(input_path),
            output_path=_build_output_path(task_id, output_format, owner_user_id),
            file_type=file_type,
            workflow_name=workflow_name,
            dataset_id=str(data_source_id),
            task_id=task_id,
            persist_state=True,
            output_format=output_format,
            owner_user_id=str(owner_user_id),
        )
        try:
            await update_cleaning_task_status(
                db,
                task_id=uuid.UUID(task_id),
                owner_user_id=owner_user_id,
                status=TaskStatus.PENDING,
                celery_task_id=celery_result.id,
            )
        except Exception:
            pass
        return ApiResponse(
            data=with_status_label({
                "task_id": task_id,
                "celery_task_id": celery_result.id,
                "workflow_name": workflow_name,
                "data_source_id": data_source_id,
                "status": TaskStatus.PENDING.value,
                "file_name": file_name,
            })
        )

    result = await run_cleaning_workflow(
        task_id=task_id,
        input_path=str(input_path),
        output_path=_build_output_path(task_id, output_format, owner_user_id),
        file_type=file_type,
        workflow_name=workflow_name,
        persist_state=False,
        output_format=output_format,
        owner_user_id=str(owner_user_id),
    )
    return ApiResponse(
        data=with_status_label({
            "task_id": task_id,
            "workflow_name": workflow_name,
            "status": "completed",
            "file_name": file_name,
            "quality_report": result.get("quality_report"),
        })
    )


@router.post("/batch-upload", response_model=ApiResponse)
async def batch_upload_and_clean(
    files: list[UploadFile] = File(default=[]),
    file: UploadFile | None = File(default=None),
    workflow_name: str = Form("default_clean_flow"),
    output_format: str = Form("parquet"),
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("cleaning:execute")),
) -> ApiResponse:
    """Upload multiple files — each file creates an independent cleaning task."""
    owner_user_id = get_authenticated_user_id(user)
    resolved_files = _resolve_uploaded_files(files, file)
    if not resolved_files:
        raise HTTPException(status_code=400, detail="请至少上传一个文件")

    results: list[dict[str, Any]] = []
    for f in resolved_files:
        content = await f.read()
        file_type = _detect_file_type(f.filename)
        input_path = _inputs_dir(owner_user_id) / f"{uuid.uuid4()}_{f.filename or 'input.csv'}"
        input_path.write_bytes(content)
        source_type = _source_type_for_file_type(file_type or "csv")
        task_id = str(uuid.uuid4())
        data_source_id: str | None = None
        persist = False

        try:
            data_source = await create_data_source(
                db,
                owner_user_id=owner_user_id,
                name=f"upload:{f.filename or 'input.csv'}",
                source_type=source_type,
                connection_info={"path": str(input_path), "file_name": f.filename, "file_type": file_type},
                description="Batch uploaded file data source.",
            )
            data_source_id = str(data_source.id)
            task = await create_cleaning_task(
                db,
                owner_user_id=owner_user_id,
                data_source_id=data_source.id,
                workflow_name=workflow_name,
                input_config={"input_path": str(input_path), "file_name": f.filename, "file_type": file_type, "output_format": output_format},
                status=TaskStatus.PENDING,
            )
            task_id = str(task.id)
            persist = True
        except Exception:
            persist = False

        if persist:
            celery_result = run_cleaning_task.delay(
                input_path=str(input_path),
                output_path=_build_output_path(task_id, output_format, owner_user_id),
                file_type=file_type,
                workflow_name=workflow_name,
                dataset_id=str(data_source_id),
                task_id=task_id,
                persist_state=True,
                output_format=output_format,
                owner_user_id=str(owner_user_id),
            )
            try:
                await update_cleaning_task_status(
                    db,
                    task_id=uuid.UUID(task_id),
                    owner_user_id=owner_user_id,
                    status=TaskStatus.PENDING,
                    celery_task_id=celery_result.id,
                )
            except Exception:
                pass
            results.append({
                "task_id": task_id,
                "celery_task_id": celery_result.id,
                "file_name": f.filename,
                "status": TaskStatus.PENDING.value,
                "status_label": with_status_label({"status": TaskStatus.PENDING.value})["status_label"],
            })
        else:
            result = await run_cleaning_workflow(
                task_id=task_id,
                input_path=str(input_path),
                output_path=_build_output_path(task_id, output_format, owner_user_id),
                file_type=file_type,
                workflow_name=workflow_name,
                persist_state=False,
                output_format=output_format,
                owner_user_id=str(owner_user_id),
            )
            results.append({
                "task_id": task_id,
                "file_name": f.filename,
                "status": "completed",
                "quality_report": result.get("quality_report"),
                "status_label": with_status_label({"status": "completed"})["status_label"],
            })

    return ApiResponse(data={
        "total": len(results),
        "tasks": results,
    })


@router.post("/preview", response_model=ApiResponse)
async def preview_cleaning(
    workflow_name: str = Form("default_clean_flow"),
    output_format: str = Form("parquet"),
    sanitizer_strategy: str | None = Form(default=None),
    assistant_plan_json: str | None = Form(default=None),
    files: list[UploadFile] = File(default=[]),
    file: UploadFile | None = File(default=None),
    user: AuthenticatedUser = Depends(require_permission("cleaning:execute")),
) -> ApiResponse:
    owner_user_id = get_authenticated_user_id(user)
    resolved_files = _resolve_uploaded_files(files, file)
    if not resolved_files:
        raise HTTPException(status_code=400, detail="请至少上传一个文件")

    if len(resolved_files) == 1 and _is_image_file(resolved_files[0].filename):
        content = await resolved_files[0].read()
        file_type = "image"
        ocr_agent = OCRAgent(lang=["ch_sim", "en"], gpu=False)
        ocr_ctx = AgentContext(
            task_id=f"ocr-preview:{uuid.uuid4()}",
            owner_user_id=str(owner_user_id),
        )
        ocr_result = await ocr_agent.run(
            payload={
                "image_bytes": content,
                "file_suffix": Path(resolved_files[0].filename).suffix if resolved_files[0].filename else ".png",
            },
            context=ocr_ctx,
        )
        if not ocr_result.ok:
            raise HTTPException(status_code=500, detail=ocr_result.error or "OCR 识别失败")
        df_json = ocr_result.output.get("dataframe_json", "[]")
        try:
            dataframe = pd.read_json(pd.io.common.StringIO(df_json), orient="records")
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"OCR 结果解析失败：{exc}") from exc
        if dataframe.empty:
            raise HTTPException(status_code=400, detail="图片中未识别到文字内容")
        file_name = resolved_files[0].filename or "input.csv"
        input_content = content
    else:
        dataframe, file_name, file_type = await _read_multiple_files(resolved_files)
        input_content = dataframe.to_csv(index=False).encode("utf-8")

    normalized_output_format = _normalize_output_format(output_format)
    normalized_sanitizer = sanitizer_strategy or "none"
    assistant_plan = _parse_assistant_plan_json(assistant_plan_json)

    preview_id = str(uuid.uuid4())
    task_id = str(uuid.uuid4())
    input_path = _inputs_dir(owner_user_id) / f"{preview_id}_{file_name}"
    input_path.write_bytes(input_content)
    output_path = _build_output_path(task_id, normalized_output_format, owner_user_id)

    result = await run_cleaning_workflow(
        task_id=task_id,
        dataframe=dataframe.copy(),
        input_path=str(input_path),
        output_path=output_path,
        file_type=file_type,
        workflow_name=workflow_name,
        persist_state=False,
        output_format=normalized_output_format,
        sanitizer_strategy=normalized_sanitizer,
        owner_user_id=str(owner_user_id),
    )

    preview_payload = {
        "preview_id": preview_id,
        "owner_user_id": str(owner_user_id),
        "task_id": task_id,
        "workflow_name": workflow_name,
        "output_format": normalized_output_format,
        "sanitizer_strategy": normalized_sanitizer,
        "file_name": file_name,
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
            "sample_output": result.get("sample_output"),
        },
    }
    _write_preview_record(owner_user_id, preview_payload)
    return ApiResponse(data=UploadPreviewRead.model_validate(preview_payload))


@router.get("/preview/{preview_id}", response_model=ApiResponse)
async def get_preview(
    preview_id: str,
    user: AuthenticatedUser = Depends(require_permission("cleaning:read")),
) -> ApiResponse:
    owner_user_id = get_authenticated_user_id(user)
    preview_payload = _load_preview_record(owner_user_id, preview_id)
    return ApiResponse(data=UploadPreviewRead.model_validate(preview_payload))


@router.post("/confirm-rules", response_model=ApiResponse)
async def confirm_rules(
    payload: ConfirmRulesRequest = Body(...),
    user: AuthenticatedUser = Depends(require_permission("cleaning:execute")),
) -> ApiResponse:
    owner_user_id = get_authenticated_user_id(user)
    compiler = RuleCompiler()
    rules, yaml_path = compiler.compile_and_persist(
        suggestions=payload.confirmed_rules,
        task_id=f"{owner_user_id.hex}-{payload.task_id}",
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
    files: list[UploadFile] = File(default=[]),
    file: UploadFile | None = File(default=None),
    user: AuthenticatedUser = Depends(require_permission("cleaning:execute")),
) -> ApiResponse:
    """Preview cleaning results using user-confirmed rules instead of default YAML rules."""
    owner_user_id = get_authenticated_user_id(user)
    resolved_files = _resolve_uploaded_files(files, file)
    if not resolved_files:
        raise HTTPException(status_code=400, detail="请至少上传一个文件")

    if len(resolved_files) == 1 and _is_image_file(resolved_files[0].filename):
        content = await resolved_files[0].read()
        file_type = "image"
        ocr_agent = OCRAgent(lang=["ch_sim", "en"], gpu=False)
        ocr_ctx = AgentContext(
            task_id=f"ocr-preview-rules:{uuid.uuid4()}",
            owner_user_id=str(owner_user_id),
        )
        ocr_result = await ocr_agent.run(
            payload={
                "image_bytes": content,
                "file_suffix": Path(resolved_files[0].filename).suffix if resolved_files[0].filename else ".png",
            },
            context=ocr_ctx,
        )
        if not ocr_result.ok:
            raise HTTPException(status_code=500, detail=ocr_result.error or "OCR 识别失败")
        df_json = ocr_result.output.get("dataframe_json", "[]")
        try:
            dataframe = pd.read_json(pd.io.common.StringIO(df_json), orient="records")
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"OCR 结果解析失败：{exc}") from exc
        if dataframe.empty:
            raise HTTPException(status_code=400, detail="图片中未识别到文字内容")
        file_name = resolved_files[0].filename or "input.csv"
        input_content = content
    else:
        dataframe, file_name, file_type = await _read_multiple_files(resolved_files)
        input_content = dataframe.to_csv(index=False).encode("utf-8")

    normalized_output_format = _normalize_output_format(output_format)

    try:
        confirmed_rules = json.loads(confirmed_rules_json)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"confirmed_rules_json 无效：{exc}") from exc
    if not isinstance(confirmed_rules, list):
        raise HTTPException(status_code=400, detail="confirmed_rules_json 必须是 JSON 数组")

    preview_id = str(uuid.uuid4())
    task_id = str(uuid.uuid4())
    input_path = _inputs_dir(owner_user_id) / f"{preview_id}_{file_name}"
    input_path.write_bytes(input_content)
    output_path = _build_output_path(task_id, normalized_output_format, owner_user_id)

    if confirmed_rules:
        compiler = RuleCompiler()
        compiled_rules, yaml_path = compiler.compile_and_persist(
            suggestions=confirmed_rules,
            task_id=f"{owner_user_id.hex}-{task_id}",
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
        owner_user_id=str(owner_user_id),
    )

    preview_payload = {
        "preview_id": preview_id,
        "owner_user_id": str(owner_user_id),
        "task_id": task_id,
        "workflow_name": workflow_name,
        "output_format": normalized_output_format,
        "file_name": file_name,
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
            "sample_output": result.get("sample_output"),
        },
    }
    _write_preview_record(owner_user_id, preview_payload)
    return ApiResponse(data=UploadPreviewRead.model_validate(preview_payload))


@router.post("/confirm/{preview_id}", response_model=ApiResponse)
async def confirm_preview_and_clean(
    preview_id: str,
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("cleaning:execute")),
) -> ApiResponse:
    owner_user_id = get_authenticated_user_id(user)
    preview_payload = _load_preview_record(owner_user_id, preview_id)
    input_path = Path(str(preview_payload.get("input_path") or ""))
    if not input_path.exists():
        raise HTTPException(status_code=404, detail="预览输入文件不存在")

    preview_task_id = preview_payload["task_id"]
    resolved_task_id = preview_task_id
    persist_state = True
    persistence_mode = "database"

    try:
        task_uuid = uuid.UUID(preview_task_id)
        task = await get_cleaning_task(db, task_uuid, owner_user_id=owner_user_id)
        if task is None:
            data_source = await create_data_source(
                db,
                owner_user_id=owner_user_id,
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
                owner_user_id=owner_user_id,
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
            await update_cleaning_task_status(
                db,
                task_id=task.id,
                owner_user_id=owner_user_id,
                status=TaskStatus.PENDING,
            )
        resolved_task_id = str(task.id)
    except Exception:
        persist_state = False
        persistence_mode = "ephemeral"
        resolved_task_id = str(uuid.uuid4())

    output_format = str(preview_payload.get("output_format") or "parquet")
    sanitizer_strategy = str(preview_payload.get("sanitizer_strategy") or "none")
    celery_result = run_cleaning_task.delay(
        input_path=str(input_path),
        output_path=_build_output_path(resolved_task_id, output_format, owner_user_id),
        file_type=preview_payload["file_type"],
        workflow_name=preview_payload["workflow_name"],
        task_id=resolved_task_id,
        persist_state=persist_state,
        output_format=output_format,
        sanitizer_strategy=sanitizer_strategy,
        owner_user_id=str(owner_user_id),
    )
    return ApiResponse(
        data=with_status_label({
            "preview_id": preview_id,
            "task_id": resolved_task_id,
            "celery_task_id": celery_result.id,
            "status": TaskStatus.PENDING.value,
            "workflow_name": preview_payload["workflow_name"],
            "output_format": output_format,
            "input_path": str(input_path),
            "persistence_mode": persistence_mode,
        })
    )


@router.get("", response_model=ApiResponse)
async def list_tasks(
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("cleaning:read")),
) -> ApiResponse:
    owner_user_id = get_authenticated_user_id(user)
    if is_db_temporarily_unavailable():
        raise HTTPException(status_code=503, detail="数据库暂时不可用")
    try:
        tasks = await list_cleaning_tasks(db, owner_user_id=owner_user_id)
    except Exception as exc:
        mark_db_unavailable(exc, "Cleaning task listing failed")
        raise HTTPException(status_code=503, detail="数据库暂时不可用") from exc

    from backend.core.graph_state import derive_node_states, read_node_progress

    summaries: list[dict[str, Any]] = []
    for task in tasks:
        summary = CleaningTaskSummary.model_validate(task).model_dump()
        node_states = None
        if task.status in ("pending", "running"):
            node_states = await read_node_progress(str(task.id))
        if not node_states:
            node_states = derive_node_states((task.agent_topology or {}).get("node_history"))
        if node_states:
            summary["node_states"] = node_states
        summaries.append(summary)

    return ApiResponse(data=summaries)


@router.get("/{task_id}/download")
async def download_output_file(
    task_id: str,
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("cleaning:read")),
):
    owner_user_id = get_authenticated_user_id(user)
    if is_db_temporarily_unavailable():
        raise HTTPException(status_code=503, detail="数据库暂时不可用")

    try:
        task_uuid = uuid.UUID(task_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="任务不存在") from exc
    task = await get_cleaning_task(db, task_uuid, owner_user_id=owner_user_id)
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")

    agent_topology = task.agent_topology or {}
    output_path = agent_topology.get("output_path")
    if not output_path:
        raise HTTPException(status_code=404, detail="当前任务暂无可下载输出文件")

    path = Path(output_path)
    if not path.exists() or not path.is_file():
        raise HTTPException(status_code=404, detail="输出文件不存在")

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
    owner_user_id = get_authenticated_user_id(user)
    if is_db_temporarily_unavailable():
        raise HTTPException(status_code=503, detail="数据库暂时不可用")
    try:
        task_uuid = uuid.UUID(task_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="任务不存在") from exc
    task = await get_cleaning_task(db, task_uuid, owner_user_id=owner_user_id)
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    return ApiResponse(data=CleaningTaskRead.model_validate(task))


@router.api_route("/{task_id}", methods=["DELETE"], response_model=ApiResponse)
async def delete_task(
    task_id: str,
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("cleaning:execute")),
) -> ApiResponse:
    owner_user_id = get_authenticated_user_id(user)
    if is_db_temporarily_unavailable():
        raise HTTPException(status_code=503, detail="数据库暂时不可用")
    try:
        deleted = await delete_cleaning_task(db, uuid.UUID(task_id), owner_user_id=owner_user_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="任务不存在") from exc
    except Exception as exc:
        mark_db_unavailable(exc, "Cleaning task deletion failed")
        raise HTTPException(status_code=503, detail="数据库暂时不可用") from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="任务不存在")
    return ApiResponse(data={"task_id": task_id, "deleted": True})


@router.post("/ocr-preview", response_model=ApiResponse)
async def ocr_preview(
    file: UploadFile = File(...),
    lang: str = Form("ch_sim,en"),
    user: AuthenticatedUser = Depends(require_permission("cleaning:execute")),
) -> ApiResponse:
    """Upload an image, run OCR, and return extracted text for user confirmation."""
    owner_user_id = get_authenticated_user_id(user)
    if not _is_image_file(file.filename):
        raise HTTPException(
            status_code=400,
            detail=f"不支持的文件格式，仅支持图片: {', '.join(sorted(SUPPORTED_IMAGE_SUFFIXES))}",
        )

    content = await file.read()
    ocr_agent = OCRAgent(lang=[item.strip() for item in lang.split(",") if item.strip()], gpu=False)
    context = AgentContext(task_id=f"ocr-preview:{uuid.uuid4()}", owner_user_id=str(owner_user_id))
    result = await ocr_agent.run(
        payload={
            "image_bytes": content,
            "file_suffix": Path(file.filename).suffix if file.filename else ".png",
        },
        context=context,
    )

    if not result.ok:
        raise HTTPException(status_code=500, detail=result.error or "OCR 识别失败")

    return ApiResponse(data={
        "file_name": file.filename,
        "success": result.output.get("success"),
        "text_lines": result.output.get("text_lines", []),
        "row_count": result.output.get("row_count", 0),
        "column_count": result.output.get("column_count", 0),
    })


@router.post("/ocr-upload", response_model=ApiResponse)
async def ocr_upload_and_clean(
    file: UploadFile = File(...),
    workflow_name: str = Form("ocr_clean_flow"),
    output_format: str = Form("parquet"),
    lang: str = Form("ch_sim,en"),
    db: AsyncSession = Depends(get_db_session),
    user: AuthenticatedUser = Depends(require_permission("cleaning:execute")),
) -> ApiResponse:
    """Upload an image → OCR → DataFrame → cleaning pipeline."""
    owner_user_id = get_authenticated_user_id(user)
    if not _is_image_file(file.filename):
        raise HTTPException(
            status_code=400,
            detail=f"不支持的文件格式，仅支持图片: {', '.join(sorted(SUPPORTED_IMAGE_SUFFIXES))}",
        )

    content = await file.read()
    lang_list = [item.strip() for item in lang.split(",") if item.strip()]
    ocr_agent = OCRAgent(lang=lang_list, gpu=False)
    context = AgentContext(task_id=f"ocr-upload:{uuid.uuid4()}", owner_user_id=str(owner_user_id))
    ocr_result = await ocr_agent.run(
        payload={
            "image_bytes": content,
            "file_suffix": Path(file.filename).suffix if file.filename else ".png",
        },
        context=context,
    )

    if not ocr_result.ok:
        raise HTTPException(status_code=500, detail=ocr_result.error or "OCR 识别失败")

    df_json = ocr_result.output.get("dataframe_json", "[]")
    try:
        ocr_dataframe = pd.read_json(pd.io.common.StringIO(df_json), orient="records")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"OCR 结果解析失败: {exc}") from exc

    if ocr_dataframe.empty:
        raise HTTPException(status_code=422, detail="图片中未检测到文字，请上传包含文字的图片")

    normalized_output_format = _normalize_output_format(output_format)
    intermediate_format = "csv"
    output_file_name = Path(file.filename or "ocr_input.png").stem + f".{intermediate_format}"
    input_path = _inputs_dir(owner_user_id) / f"{uuid.uuid4()}_{output_file_name}"
    PandasProcessor.write_file(ocr_dataframe, input_path, intermediate_format)

    source_type = _source_type_for_file_type(intermediate_format)
    task_id = str(uuid.uuid4())
    data_source_id: str | None = None
    persist = False

    try:
        data_source = await create_data_source(
            db,
            owner_user_id=owner_user_id,
            name=f"ocr-upload:{file.filename or 'ocr_input.png'}",
            source_type=source_type,
            connection_info={"path": str(input_path), "file_name": output_file_name, "origin": "ocr"},
            description="OCR extracted data source from uploaded image.",
        )
        data_source_id = str(data_source.id)
        task = await create_cleaning_task(
            db,
            owner_user_id=owner_user_id,
            data_source_id=data_source.id,
            workflow_name=workflow_name,
            input_config={
                "input_path": str(input_path),
                "file_name": output_file_name,
                "file_type": intermediate_format,
                "output_format": normalized_output_format,
                "origin": "ocr",
                "ocr_lang": lang_list,
                "ocr_source_file": file.filename,
            },
            status=TaskStatus.PENDING,
        )
        task_id = str(task.id)
        persist = True
    except Exception:
        persist = False

    if persist:
        celery_result = run_cleaning_task.delay(
            input_path=str(input_path),
            output_path=_build_output_path(task_id, normalized_output_format, owner_user_id),
            file_type=intermediate_format,
            workflow_name=workflow_name,
            dataset_id=str(data_source_id),
            task_id=task_id,
            persist_state=True,
            output_format=normalized_output_format,
            owner_user_id=str(owner_user_id),
        )
        try:
            await update_cleaning_task_status(
                db,
                task_id=uuid.UUID(task_id),
                owner_user_id=owner_user_id,
                status=TaskStatus.PENDING,
                celery_task_id=celery_result.id,
            )
        except Exception:
            pass
        return ApiResponse(
            data=with_status_label({
                "task_id": task_id,
                "celery_task_id": celery_result.id,
                "workflow_name": workflow_name,
                "data_source_id": data_source_id,
                "status": TaskStatus.PENDING.value,
                "file_name": file.filename,
                "ocr_row_count": ocr_result.output.get("row_count", 0),
            })
        )

    result = await run_cleaning_workflow(
        task_id=task_id,
        dataframe=ocr_dataframe,
        input_path=str(input_path),
        output_path=_build_output_path(task_id, normalized_output_format, owner_user_id),
        file_type=intermediate_format,
        workflow_name=workflow_name,
        persist_state=False,
        output_format=normalized_output_format,
        owner_user_id=str(owner_user_id),
    )
    return ApiResponse(
        data=with_status_label({
            "task_id": task_id,
            "workflow_name": workflow_name,
            "status": "completed",
            "file_name": file.filename,
            "ocr_row_count": ocr_result.output.get("row_count", 0),
            "quality_report": result.get("quality_report"),
        })
    )
