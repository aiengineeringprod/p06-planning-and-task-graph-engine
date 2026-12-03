export type Role = "engineer" | "operator";
export type Planner = "fixture" | "supplied" | "azure_openai";
export type Template = "release_checklist" | "data_pipeline" | "incident_triage";
export type Scenario =
  | "none"
  | "transient_failure"
  | "timeout_then_retry"
  | "retries_exhausted"
  | "unknown_outcome"
  | "cancel_after_wave"
  | "slow_verification"
  | "cyclic_proposal"
  | "unknown_tool";
export type TaskState =
  | "pending"
  | "ready"
  | "running"
  | "succeeded"
  | "failed"
  | "blocked"
  | "denied"
  | "unknown_outcome"
  | "cancelled";
export type RunStatus =
  | "running"
  | "succeeded"
  | "failed"
  | "cancelled"
  | "deadline_exceeded"
  | "unknown_outcome"
  | "rejected";

export interface Session {
  tenant_id: string;
  caller_id: string;
  role: Role;
}

export interface Limits {
  max_tasks: number;
  max_depth: number;
  max_attempts: number;
  max_parallel: number;
  tool_call_budget: number;
  deadline_seconds: number;
}

export interface TaskSpec {
  id: string;
  title: string;
  tool: string;
  depends_on: string[];
}

export interface GraphProposal {
  tasks: TaskSpec[];
}

export interface AttemptView {
  number: number;
  outcome: string;
  code: string | null;
  backoff_ms: number;
  duration_ms: number;
}

export interface TaskView extends TaskSpec {
  layer: number;
  side_effect: string;
  state: TaskState;
  attempts: AttemptView[];
  output: string | null;
  error_code: string | null;
}

export interface TimelineEvent {
  step: number;
  task_id: string | null;
  from_state: string | null;
  to_state: string;
  note: string;
}

export interface AuditEvent {
  at: string;
  actor: string;
  action: string;
  outcome: string;
  policy_version: string;
}

export interface ErrorInfo {
  category: string;
  code: string;
  message: string;
}

export interface RunRecord {
  id: string;
  tenant_id: string;
  caller_id: string;
  purpose: string;
  correlation_id: string | null;
  planner: Planner;
  template: string | null;
  scenario: Scenario;
  planner_version: string;
  goal_chars: number;
  status: RunStatus;
  limits: Limits;
  tasks: TaskView[];
  layers: string[][];
  timeline: TimelineEvent[];
  audit: AuditEvent[];
  tool_calls: number;
  tool_call_budget: number;
  policy_denials: number;
  latency_ms: number | null;
  error: ErrorInfo | null;
  trace_id: string;
  policy_version: string;
  created_at: string;
  completed_at: string | null;
}

export interface ToolInfo {
  name: string;
  description: string;
  min_role: Role;
  side_effect: "none" | "internal" | "external";
  idempotent: boolean;
  duration_ms: number;
}

export interface TemplateInfo {
  name: Template;
  description: string;
  proposal: GraphProposal;
}

export interface PlannerInfo {
  name: Planner;
  configured: boolean;
  version: string;
  description: string;
}

export interface ValidationReport {
  valid: boolean;
  issues: { code: string; message: string; task_id: string | null }[];
  layers: string[][];
  depth: number;
  edges: number;
}

export interface ApiOperation {
  path: string;
  method: string;
  summary: string;
}
