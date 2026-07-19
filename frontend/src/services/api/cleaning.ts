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
  file?: File | null;
  userGoal: string;
  workflowName: string;
  outputFormat?: string;
  messages?: CleaningConversationMessage[];
}

export interface PreviewCleaningPayload {
  file: File;
  workflowName: string;
  outputFormat: string;
  assistantPlan?: CleaningPlan | null;
}

export interface PreviewWithRulesPayload {
  file: File;
  workflowName: string;
  outputFormat: string;
  confirmedRules: RuleSuggestion[];
}

export function listCleaningTasks(): Promise<CleaningTaskSummary[]> {
  return unwrapData(http.get("/cleaning"));
}

export function getCleaningTask(taskId: string): Promise<CleaningTaskRead> {
  return unwrapData(http.get(`/cleaning/${taskId}`));
}

export function planCleaning(payload: PlanCleaningPayload): Promise<CleaningPlanResponse> {
  const formData = new FormData();
  formData.append("user_goal", payload.userGoal);
  formData.append("workflow_name", payload.workflowName);
  if (payload.outputFormat) {
    formData.append("output_format", payload.outputFormat);
  }
  if (payload.messages && payload.messages.length > 0) {
    formData.append("messages_json", JSON.stringify(payload.messages));
  }
  if (payload.file) {
    formData.append("file", payload.file);
  }
  return unwrapData(http.post("/cleaning/plan", formData));
}

export function previewCleaning(payload: PreviewCleaningPayload): Promise<UploadPreviewRead> {
  const formData = new FormData();
  formData.append("workflow_name", payload.workflowName);
  formData.append("output_format", payload.outputFormat);
  if (payload.assistantPlan) {
    formData.append("assistant_plan_json", JSON.stringify(payload.assistantPlan));
  }
  formData.append("file", payload.file);
  return unwrapData(http.post("/cleaning/preview", formData));
}

export function confirmPreview(previewId: string): Promise<PreviewConfirmResponse> {
  return unwrapData(http.post(`/cleaning/confirm/${previewId}`));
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
  formData.append("confirmed_rules_json", JSON.stringify(payload.confirmedRules));
  formData.append("file", payload.file);
  return unwrapData(http.post("/cleaning/preview-with-rules", formData));
}
