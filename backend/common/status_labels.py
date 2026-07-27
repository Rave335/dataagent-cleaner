"""Chinese display labels for machine-readable status codes."""

from __future__ import annotations

from typing import Any


STATUS_LABELS: dict[str, str] = {
    "pending": "待执行",
    "queued": "已排队",
    "running": "进行中",
    "success": "成功",
    "completed": "已完成",
    "failed": "失败",
    "error": "异常",
    "skipped": "已跳过",
    "paused": "已暂停",
    "rollback": "已回滚",
    "ok": "正常",
    "healthy": "健康",
    "degraded": "降级",
    "preview_ok": "预览校验通过",
    "no_changes": "无变更",
    "cancelled": "已取消",
    "unknown": "未知状态",
}


def get_status_label(status: Any) -> str:
    """Return a Chinese label while preserving the original status code."""
    normalized = str(status or "").strip().lower()
    return STATUS_LABELS.get(normalized, "未知状态")


def with_status_label(payload: dict[str, Any]) -> dict[str, Any]:
    """Copy a status payload and add its Chinese display label."""
    return {**payload, "status_label": get_status_label(payload.get("status"))}
