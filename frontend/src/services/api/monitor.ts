import { http, unwrapData } from "@/services/http";
import type {
  RollbackRequest,
  RollbackResult,
  TaskEventsResponse,
  TaskLogsResponse,
  TaskMonitorResponse,
  TaskQualityResponse
} from "@/types/api";

export function getTaskMonitor(taskId: string): Promise<TaskMonitorResponse> {
  return unwrapData(http.get(`/monitor/tasks/${taskId}`, { params: { _ts: Date.now() } }));
}

export function getTaskQuality(taskId: string): Promise<TaskQualityResponse> {
  return unwrapData(http.get(`/monitor/tasks/${taskId}/quality`, { params: { _ts: Date.now() } }));
}

export function getTaskLogs(taskId: string): Promise<TaskLogsResponse> {
  return unwrapData(http.get(`/monitor/tasks/${taskId}/logs`, { params: { _ts: Date.now() } }));
}

export function getTaskEvents(taskId: string): Promise<TaskEventsResponse> {
  return unwrapData(http.get(`/monitor/tasks/${taskId}/events`, { params: { _ts: Date.now() } }));
}

export function rollbackTable(payload: RollbackRequest): Promise<RollbackResult> {
  return unwrapData(http.post("/monitor/rollback", payload));
}
