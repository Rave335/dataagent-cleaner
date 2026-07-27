import { http, unwrapData } from "@/services/http";
import type {
  CleaningConversationMessage,
  CleaningPlan,
  CleaningPlanResponse,
  CleaningTaskRead,
  CleaningTaskSummary,
  ConfirmRulesPayload,
  ConfirmRulesResponse,
  PreviewConfirmResponse,
  RuleSuggestion,
  UploadPreviewRead
} from "@/types/api";

export interface PlanCleaningPayload {
  files?: File[] | null;
  userGoal: string;
  workflowName: string;
  outputFormat?: string;
  sanitizerStrategy?: string;
  messages?: CleaningConversationMessage[];
}

export interface PreviewCleaningPayload {
  files: File[];
  workflowName: string;
  outputFormat: string;
  sanitizerStrategy?: string;
  assistantPlan?: CleaningPlan | null;
}

export interface PreviewWithRulesPayload {
  files: File[];
  workflowName: string;
  outputFormat: string;
  sanitizerStrategy?: string;
  confirmedRules: RuleSuggestion[];
}

export interface BatchUploadPayload {
  files: File[];
  workflowName: string;
  outputFormat: string;
}

export interface BatchUploadResult {
  total: number;
  tasks: {
    task_id: string;
    celery_task_id?: string;
    file_name: string;
    status: string;
    status_label?: string;
    quality_report?: Record<string, unknown>;
  }[];
}

export function listCleaningTasks(): Promise<CleaningTaskSummary[]> {
  return unwrapData(http.get("/cleaning", { params: { _ts: Date.now() } }));
}

export function getCleaningTask(taskId: string): Promise<CleaningTaskRead> {
  return unwrapData(http.get(`/cleaning/${taskId}`));
}

export function deleteCleaningTask(taskId: string): Promise<{ task_id: string; deleted: boolean }> {
  return unwrapData(http.delete(`/cleaning/${taskId}`));
}

export function planCleaning(payload: PlanCleaningPayload): Promise<CleaningPlanResponse> {
  const formData = new FormData();
  formData.append("user_goal", payload.userGoal);
  formData.append("workflow_name", payload.workflowName);
  if (payload.outputFormat) {
    formData.append("output_format", payload.outputFormat);
  }
  if (payload.sanitizerStrategy) {
    formData.append("sanitizer_strategy", payload.sanitizerStrategy);
  }
  if (payload.messages && payload.messages.length > 0) {
    formData.append("messages_json", JSON.stringify(payload.messages));
  }
  if (payload.files && payload.files.length > 0) {
    payload.files.forEach((f) => formData.append("files", f));
  }
  return unwrapData(http.post("/cleaning/plan", formData, { timeout: 120_000 }));
}

export function previewCleaning(payload: PreviewCleaningPayload): Promise<UploadPreviewRead> {
  const formData = new FormData();
  formData.append("workflow_name", payload.workflowName);
  formData.append("output_format", payload.outputFormat);
  if (payload.sanitizerStrategy) {
    formData.append("sanitizer_strategy", payload.sanitizerStrategy);
  }
  if (payload.assistantPlan) {
    formData.append("assistant_plan_json", JSON.stringify(payload.assistantPlan));
  }
  payload.files.forEach((f) => formData.append("files", f));
  return unwrapData(http.post("/cleaning/preview", formData, { timeout: 120_000 }));
}

export function batchUpload(payload: BatchUploadPayload): Promise<BatchUploadResult> {
  const formData = new FormData();
  formData.append("workflow_name", payload.workflowName);
  formData.append("output_format", payload.outputFormat);
  payload.files.forEach((f) => formData.append("files", f));
  return unwrapData(http.post("/cleaning/batch-upload", formData, { timeout: 300_000 }));
}

export function confirmPreview(previewId: string): Promise<PreviewConfirmResponse> {
  return unwrapData(http.post(`/cleaning/confirm/${previewId}`, {}, { timeout: 120_000 }));
}

export function confirmRules(payload: ConfirmRulesPayload): Promise<ConfirmRulesResponse> {
  return unwrapData(http.post("/cleaning/confirm-rules", payload));
}

export async function downloadCleaningOutput(
  taskId: string,
): Promise<{ blob: Blob; filename: string }> {
  const response = await http.get(`/cleaning/${taskId}/download`, {
    responseType: "blob",
  });

  const contentDisposition: string =
    (response.headers as Record<string, string>)["content-disposition"] || "";
  const filenameMatch = contentDisposition.match(
    /filename[^;=\n]*=((['"]).*?\2|[^;\n]*)/,
  );
  const filename = filenameMatch
    ? filenameMatch[1].replace(/['"]/g, "")
    : `${taskId}.download`;

  return { blob: response.data as Blob, filename };
}

export function previewWithRules(payload: PreviewWithRulesPayload): Promise<UploadPreviewRead> {
  const formData = new FormData();
  formData.append("workflow_name", payload.workflowName);
  formData.append("output_format", payload.outputFormat);
  if (payload.sanitizerStrategy) {
    formData.append("sanitizer_strategy", payload.sanitizerStrategy);
  }
  formData.append("confirmed_rules_json", JSON.stringify(payload.confirmedRules));
  payload.files.forEach((f) => formData.append("files", f));
  return unwrapData(http.post("/cleaning/preview-with-rules", formData, { timeout: 120_000 }));
}

export interface OCRPreviewResult {
  file_name: string;
  success: boolean;
  text_lines: { line_index: number; text: string; confidence: number }[];
  row_count: number;
  column_count: number;
}

export interface OCRUploadPayload {
  file: File;
  workflowName: string;
  outputFormat: string;
  lang?: string;
}

export interface OCRUploadResult {
  task_id: string;
  workflow_name: string;
  data_source_id: string;
  status: string;
  status_label?: string;
  file_name: string;
  ocr_row_count: number;
}

export function ocrPreview(file: File, lang?: string): Promise<OCRPreviewResult> {
  const formData = new FormData();
  formData.append("file", file);
  if (lang) {
    formData.append("lang", lang);
  }
  return unwrapData(http.post("/cleaning/ocr-preview", formData, { timeout: 120_000 }));
}

export function ocrUpload(payload: OCRUploadPayload): Promise<OCRUploadResult> {
  const formData = new FormData();
  formData.append("file", payload.file);
  formData.append("workflow_name", payload.workflowName);
  formData.append("output_format", payload.outputFormat);
  console.log("[ocrUpload] output_format =", payload.outputFormat);
  if (payload.lang) {
    formData.append("lang", payload.lang);
  }
  return unwrapData(http.post("/cleaning/ocr-upload", formData, { timeout: 120_000 }));
}
