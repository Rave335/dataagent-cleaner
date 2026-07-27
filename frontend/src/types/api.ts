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
  session_id?: string | null;
}

export interface AuthSessionRead {
  session_id: string;
  username: string;
  role: string;
  user_id?: string | null;
  client_ip?: string | null;
  user_agent?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
  expires_at?: string | null;
  current: boolean;
}

export interface AuthSessionListResponse {
  items: AuthSessionRead[];
}

export interface HealthCheck {
  status: string;
  status_label?: string;
  postgres: string;
  postgres_label?: string;
  redis: string;
  redis_label?: string;
  neo4j: string;
  neo4j_label?: string;
  chroma: string;
  chroma_label?: string;
  minio: string;
  minio_label?: string;
}

export interface RoleRead {
  id: string;
  name: string;
  description?: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface RolePermissionRead {
  id: string;
  permission: string;
  created_at: string;
}

export interface RoleWithPermissionsRead extends RoleRead {
  permissions: string[];
}

export interface UserAccountRead {
  id: string;
  username: string;
  display_name?: string | null;
  is_active: boolean;
  last_login_at?: string | null;
  created_at: string;
  updated_at: string;
  role: RoleRead;
}

export interface UserRegisterRequest {
  username: string;
  password: string;
  role: string;
  display_name?: string | null;
}

export interface UserRegisterResponse {
  id: string;
  username: string;
  display_name?: string | null;
  role: RoleRead;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface UserRolePermissionRead {
  role: string;
  permissions: string[];
}

export interface PermissionDescriptorRead {
  code: string;
  label: string;
}

export interface PermissionCatalogRead {
  items: PermissionDescriptorRead[];
}

export interface RolePermissionUpdateRequest {
  permissions: string[];
}

export interface RolePermissionUpdateResponse {
  role: string;
  permissions: string[];
}

export interface ApiAuditLogSummary {
  id: string;
  user_id?: string | null;
  username?: string | null;
  path: string;
  method: string;
  status_code: number;
  client_ip?: string | null;
  created_at: string;
}

export interface ApiAuditLogRead extends ApiAuditLogSummary {
  user_agent?: string | null;
  detail?: Record<string, unknown> | null;
}

export interface PageResponse<T> {
  total: number;
  page: number;
  page_size: number;
  items: T[];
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

export interface WorkflowNodeProgress {
  status: string;
  status_label?: string;
  hint?: string;
  duration_ms?: number | null;
}

export interface CleaningTaskSummary {
  id: string;
  workflow_name: string;
  status: string;
  status_label?: string;
  total_rows?: number | null;
  cleaned_rows?: number | null;
  quality_score?: number | null;
  created_at: string;
  node_states?: Record<string, WorkflowNodeProgress> | null;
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

export interface RuleSuggestion {
  rule_name: string;
  rule_type: string;
  reason?: string;
  target_columns: string[];
  params_template: Record<string, unknown>;
  enabled: boolean;
  editable: boolean;
  [key: string]: unknown;
}

export interface CleaningPlan {
  workflow_name: string;
  output_format: string;
  sanitizer_strategy?: string | null;
  source_type?: string | null;
  target_columns: string[];
  cleaning_goals: string[];
  quality_checks: string[];
  rule_suggestions: RuleSuggestion[];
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

export interface ConfirmRulesPayload {
  task_id: string;
  confirmed_rules: RuleSuggestion[];
  workflow_name: string;
  output_format?: string | null;
}

export interface ConfirmRulesResponse {
  task_id: string;
  yaml_path: string;
  rules_count: number;
  confirmed_rules: RuleSuggestion[];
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
  confirmed_rules?: RuleSuggestion[] | null;
  compiled_rules_path?: string | null;
  rules_count?: number | null;
  preview_summary: UploadPreviewSummary;
}

export interface PreviewConfirmResponse {
  preview_id: string;
  task_id: string;
  status: string;
  status_label?: string;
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

export interface KnowledgeSearchResult {
  query: string;
  generated_queries: string[];
  reranked_context: KnowledgeContextItem[];
  prompt_context: string;
  graph_context: KnowledgeContextItem[];
  vector_context: KnowledgeContextItem[];
  services: { neo4j: string; chroma: string };
  degraded: boolean;
}

export interface KnowledgeContextItem {
  source: string;
  content: string;
  metadata: Record<string, unknown>;
  score: number;
}

export interface GraphNodeItem {
  labels: string[];
  properties: Record<string, unknown>;
}

export interface FieldLineage {
  field: Record<string, unknown> | null;
  rules: Record<string, unknown>[];
  cases: Record<string, unknown>[];
  datasets: Record<string, unknown>[];
}
