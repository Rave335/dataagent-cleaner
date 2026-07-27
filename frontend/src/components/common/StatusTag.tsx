import { Tag } from "antd";

import { getTaskStatusMeta } from "@/utils/format";

interface StatusTagProps {
  status?: string;
  label?: string;
}

export function TaskStatusTag({ status, label }: StatusTagProps) {
  const meta = getTaskStatusMeta(status);
  return <Tag color={meta.color}>{label || meta.label}</Tag>;
}

export function ServiceStatusTag({ status, label }: StatusTagProps) {
  const normalized = (status || "").toLowerCase();
  if (label) {
    if (normalized === "ok" || normalized === "healthy") {
      return <Tag color="success">{label}</Tag>;
    }
    if (normalized === "degraded") {
      return <Tag color="warning">{label}</Tag>;
    }
    if (normalized === "error") {
      return <Tag color="error">{label}</Tag>;
    }
    return <Tag>{label}</Tag>;
  }
  if (normalized === "ok" || normalized === "healthy") {
    return <Tag color="success">正常</Tag>;
  }
  if (normalized === "degraded") {
    return <Tag color="warning">降级</Tag>;
  }
  if (normalized === "error") {
    return <Tag color="error">异常</Tag>;
  }
  return <Tag>未知</Tag>;
}
