import dayjs from "dayjs";

export function formatDateTime(value?: string | null): string {
  if (!value) {
    return "--";
  }
  return dayjs(value).format("YYYY-MM-DD HH:mm:ss");
}

export function formatNumber(value?: number | null): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "--";
  }
  return new Intl.NumberFormat("zh-CN").format(value);
}

export function formatPercent(value?: number | null, digits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "--";
  }
  return `${value.toFixed(digits)}%`;
}

export function truncateMiddle(value: string, head = 8, tail = 6): string {
  if (value.length <= head + tail + 3) {
    return value;
  }
  return `${value.slice(0, head)}...${value.slice(-tail)}`;
}

export function safeJsonParse<T>(value: string, fallback: T): T {
  try {
    return JSON.parse(value) as T;
  } catch {
    return fallback;
  }
}

export function stringifyValue(value: unknown): string {
  if (value === null || value === undefined) {
    return "--";
  }
  if (typeof value === "string") {
    return value;
  }
  if (typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  return JSON.stringify(value, null, 2);
}

export function getTaskStatusMeta(status?: string): { color: string; label: string; progress: number } {
  switch ((status || "").toLowerCase()) {
    case "success":
      return { color: "success", label: "成功", progress: 100 };
    case "completed":
      return { color: "success", label: "已完成", progress: 100 };
    case "error":
      return { color: "error", label: "异常", progress: 100 };
    case "failed":
      return { color: "error", label: "失败", progress: 100 };
    case "running":
      return { color: "processing", label: "进行中", progress: 60 };
    case "skipped":
      return { color: "warning", label: "已跳过", progress: 100 };
    case "paused":
      return { color: "warning", label: "已暂停", progress: 45 };
    case "rollback":
      return { color: "volcano", label: "已回滚", progress: 100 };
    case "pending":
    default:
      return { color: "default", label: "待执行", progress: 15 };
  }
}

export function isTerminalStatus(status?: string): boolean {
  return ["success", "failed", "rollback"].includes((status || "").toLowerCase());
}

export function decodeJwtPayload(token?: string | null): Record<string, unknown> | null {
  if (!token) {
    return null;
  }
  const parts = token.split(".");
  if (parts.length < 2) {
    return null;
  }
  try {
    const payload = atob(parts[1].replace(/-/g, "+").replace(/_/g, "/"));
    return JSON.parse(payload) as Record<string, unknown>;
  } catch {
    return null;
  }
}
