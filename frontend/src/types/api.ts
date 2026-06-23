export interface ApiResponse<T> {
  code: number;
  message: string;
  data: T;
}

export interface AuthTokenPayload {
  access_token: string;
  refresh_token: string;
  token_type: string;
  username: string;
  role: string;
  user_id?: string | null;
}

export interface HealthCheck {
  status: string;
  postgres: string;
  redis: string;
  neo4j: string;
  chroma: string;
}

export interface DataSourceRead {
  id: string;
  name: string;
  source_type: string;
  connection_info: Record<string, unknown>;
  schema_info?: Record<string, unknown> | null;
  description?: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface DataSourceCreatePayload {
  name: string;
  source_type: string;
  connection_info: Record<string, unknown>;
  description?: string;
}

export interface CleaningTaskSummary {
  id: string;
  workflow_name: string;
  status: string;
  total_rows?: number | null;
  quality_score?: number | null;
  created_at: string;
}

export interface CleaningTaskRead extends CleaningTaskSummary {
  data_source_id: string;
  celery_task_id?: string | null;
  input_config?: Record<string, unknown> | null;
  rule_overrides?: Record<string, unknown> | null;
  agent_topology?: Record<string, unknown> | null;
  cleaned_rows?: number | null;
  error_rows?: number | null;
  started_at?: string | null;
  finished_at?: string | null;
  updated_at: string;
}

export interface CleaningConversationMessage {
  role: "assistant" | "user" | "system";
  content: string;
}

export interface CleaningPlan {
  workflow_name: string;
  output_format: string;
  source_type?: string | null;
  target_columns: string[];
  cleaning_goals: string[];
  quality_checks: string[];
  rule_suggestions: Array<Record<string, unknown>>;
  follow_up_questions: string[];
  execution_notes: string[];
  sample_observations: string[];
  risk_level: string;
  enable_semantic_repair: boolean;
  requires_confirmation: boolean;
  conversation_summary?: string | null;
}

export interface CleaningPlanResponse {
  assistant_message: string;
  plan: CleaningPlan;
  file_name?: string | null;
  file_type?: string | null;
  columns: string[];
  sample_rows: Array<Record<string, unknown>>;
  row_count?: number | null;
  knowledge_context?: string | null;
}

export interface UploadPreviewSummary {
  quality_report?: Record<string, unknown>;
  node_history?: Array<Record<string, unknown>>;
  errors?: string[];
  execution_engine?: string;
  sample_output?: Array<Record<string, unknown>>;
  [key: string]: unknown;
}

export interface UploadPreviewRead {
  preview_id: string;
  task_id: string;
  workflow_name: string;
  output_format: string;
  file_name: string;
  file_type: string;
  input_path: string;
  sample_rows: Array<Record<string, unknown>>;
  columns: string[];
  total_rows?: number | null;
  estimated_output_path?: string | null;
  assistant_plan?: CleaningPlan | null;
  preview_summary: UploadPreviewSummary;
}

export interface PreviewConfirmResponse {
  preview_id: string;
  task_id: string;
  status: string;
  workflow_name: string;
  output_format: string;
  input_path: string;
  persistence_mode: string;
}

export interface ExecutionLogRead {
  id: string;
  task_id: string;
  agent_name: string;
  node_name?: string | null;
  input_summary?: Record<string, unknown> | null;
  output_summary?: Record<string, unknown> | null;
  error_message?: string | null;
  token_usage?: number | null;
  duration_ms?: number | null;
  created_at: string;
}

export interface QualityReportRead {
  id: string;
  task_id: string;
  overall_score: number;
  completeness_score?: number | null;
  consistency_score?: number | null;
  accuracy_score?: number | null;
  details?: Record<string, unknown> | null;
  rollback_recommended: boolean;
  created_at: string;
}

export interface TaskMonitorResponse {
  task: CleaningTaskRead;
}

export interface TaskQualityResponse {
  task_id: string;
  quality_reports: QualityReportRead[];
}

export interface TaskLogsResponse {
  task_id: string;
  logs: ExecutionLogRead[];
}

export interface TaskEventsResponse {
  task_id: string;
  events: string[];
}

export interface RollbackRequest {
  table_name: string;
  namespace: string;
  snapshot_id?: string | null;
}

export interface RollbackResult extends RollbackRequest {
  success: boolean;
}

export interface RuleVersionRead {
  id: string;
  rule_name: string;
  rule_type: string;
  version: number;
  definition: Record<string, unknown>;
  source: string;
  evolved_from?: string | null;
  is_active: boolean;
  created_at: string;
}

export interface RuleVersionCreatePayload {
  rule_name: string;
  rule_type: string;
  definition: Record<string, unknown>;
  source?: string;
  evolved_from?: string | null;
}

export interface RuleActivationResult {
  rule_id: string;
  rule_name: string;
  activated_version?: number;
  deactivated_version?: number;
}
