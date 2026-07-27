export const WORKFLOW_LABELS: Record<string, string> = {
  default_clean_flow: "标准数据清洗",
  ocr_clean_flow: "图片 OCR 数据清洗",
};

export const WORKFLOW_OPTIONS = Object.entries(WORKFLOW_LABELS).map(([value, label]) => ({
  value,
  label,
}));

export function getWorkflowLabel(workflowName?: string | null): string {
  const normalized = String(workflowName || "").trim();
  if (!normalized) {
    return "--";
  }
  return WORKFLOW_LABELS[normalized] || normalized;
}

export function getWorkflowSearchText(workflowName?: string | null): string {
  const normalized = String(workflowName || "").trim();
  if (!normalized) {
    return "";
  }
  const label = getWorkflowLabel(normalized);
  return label === normalized ? normalized : `${normalized} ${label}`;
}
