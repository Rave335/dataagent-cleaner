import { Tag } from "antd";

import { getTaskStatusMeta } from "@/utils/format";

interface StatusTagProps {
  status?: string;
}

export function TaskStatusTag({ status }: StatusTagProps) {
  const meta = getTaskStatusMeta(status);
  return <Tag color={meta.color}>{meta.label}</Tag>;
}

export function ServiceStatusTag({ status }: StatusTagProps) {
  const normalized = (status || "").toLowerCase();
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
