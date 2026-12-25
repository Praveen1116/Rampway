export type RoleType = "joiner" | "manager" | "hr";
export type TaskStatus = "not_started" | "in_progress" | "completed";
export type Phase = "pre_joining" | "onboarding" | "post_onboarding";
export type Pillar = "understand" | "connect" | "build" | "contribute";
export type OwnerType = "joiner" | "manager" | "hr" | "it";
export type SurveyType = "day_30" | "day_90";

export interface Employee {
  id: string;
  name: string;
  email: string;
  department: string;
  designation: string;
  entity: string;
  role_type: RoleType;
  manager_id: string | null;
  buddy_name: string | null;
  join_date: string;
  current_phase: string;
}

export interface TaskItem {
  id: number;
  task_key: string;
  title: string;
  description: string;
  phase: Phase;
  timeline_label: string;
  pillar: Pillar;
  owner_type: OwnerType;
  owner_id: string | null;
  depends_on_key: string | null;
  is_compliance: boolean;
  is_first_win: boolean;
  target_role: string;
  sla_days: number;
  status: TaskStatus;
  due_date: string;
  completed_at: string | null;
  feedback_note: string | null;
  overdue_days: number;
  is_blocked: boolean;
}

export interface Blocker {
  task_key: string;
  title: string;
  owner_type: OwnerType;
  status: TaskStatus;
  blocked_task_keys: string[];
  blocked_days: number;
}

export interface EmployeeMetrics {
  overall_progress_pct: number;
  joiner_output_pct: number;
  company_delivery_pct: number;
  completed_tasks: number;
  total_tasks: number;
  overdue_tasks: number;
  sensitive_access_status: "LOCKED" | "UNLOCKED";
  health_score: number;
  risk_signals: string[];
  critical_path_blockers: Blocker[];
  days_to_first_win: number | null;
  first_win_completed: boolean;
  preflight_status: "READY" | "AT_RISK";
}

export interface EmployeeSummary {
  employee: Employee;
  manager_name: string | null;
  welcome_line: string;
  metrics: EmployeeMetrics;
}

export interface Survey {
  id: number;
  employee_id: string;
  survey_type: SurveyType;
  score: number | null;
  comment: string | null;
  redacted?: boolean;
  submitted_at: string;
}

export interface ActivityEvent {
  id: number;
  employee_id: string;
  event_type: string;
  title: string;
  actor_id: string | null;
  importance: "low" | "medium" | "high";
  metadata_json: string;
  created_at: string;
}

export interface Dashboard {
  employee: Employee;
  manager: Employee | null;
  welcome_line: string;
  metrics: EmployeeMetrics;
  tasks: TaskItem[];
  surveys: Survey[];
  recent_events: ActivityEvent[];
}

export interface ManagerLoad {
  manager_id: string;
  manager_name: string;
  department: string;
  active_joiners: number;
  overdue_company_tasks: number;
}

export interface ProcessDebt {
  task_key: string;
  title: string;
  owner_type: OwnerType;
  affected_joiner_count: number;
  affected_employee_ids: string[];
}

export interface CriticalPathRollup extends Blocker {
  employee_id: string;
  employee_name: string;
}

export interface HROverview {
  total_joiners: number;
  avg_progress_pct: number;
  avg_health_score: number;
  locked_access_count: number;
  phase_breakdown: Record<
    string,
    {
      completed: number;
      in_progress: number;
      not_started: number;
      total: number;
      completion_pct: number;
    }
  >;
  department_averages: Record<
    string,
    {
      count: number;
      avg_progress_pct: number;
      avg_health_score: number;
      locked_count: number;
    }
  >;
  manager_load: ManagerLoad[];
  process_debt: ProcessDebt[];
  critical_path_rollup: CriticalPathRollup[];
  survey_summary: {
    total_responses: number;
    avg_score: number | null;
    by_type: Record<string, { count: number; avg_score: number }>;
  };
  joiners: EmployeeSummary[];
}

export interface AuditLog {
  id: number;
  actor_id: string | null;
  actor_role: string;
  action: string;
  target_type: string;
  target_id: string;
  pii_masked: boolean;
  details_json: string;
  created_at: string;
}

export interface DSARExport {
  exported_at: string;
  employee: Employee;
  metrics: EmployeeMetrics;
  tasks: TaskItem[];
  surveys: Survey[];
  activity_events: ActivityEvent[];
}

export interface Citation {
  source_file: string;
  page: number;
}

export interface AgentTraceEntry {
  agent: string;
  latency_ms: number;
  summary: string;
}

export interface DraftEmail {
  subject: string;
  body: string;
  priority: "critical" | "normal";
}

export interface AIReview {
  employee_id: string;
  mode: "groq_live" | "fallback_live" | "offline_fallback";
  orchestration: string;
  pii_masked: boolean;
  masked_prompt_preview: string;
  risk_level: "critical" | "high" | "medium" | "low";
  primary_blocker_owner: "joiner" | "manager" | "hr" | "it" | "none";
  executive_summary: string;
  evidence_signals: string[];
  recommended_actions: string[];
  citations: Citation[];
  draft_email: DraftEmail;
  agent_trace: AgentTraceEntry[];
  action_id: number;
}

export interface BundledDigest {
  manager_id: string;
  manager_name: string;
  mode: "groq_live" | "fallback_live" | "offline_fallback";
  pii_masked: boolean;
  masked_prompt_preview: string;
  bundled_employee_ids: string[];
  bundled_employee_names: string[];
  email_count: number;
  draft_email: DraftEmail;
  executive_summary: string;
  latency_ms: number;
  action_id: number;
}

export interface CopilotResponse {
  answer: string;
  citations: Citation[];
  mode: "groq_live" | "fallback_live" | "offline_fallback" | "safety_escalation";
  pii_masked: boolean;
  masked_prompt_preview: string;
  safety_escalated: boolean;
}

export interface ActionQueueItem {
  id: number;
  target_owner_id: string;
  target_owner_name: string | null;
  target_owner_email: string | null;
  target_role: string;
  action_type?: string | null;
  priority: "critical" | "high" | "normal";
  bundled_employee_ids: string[];
  subject: string;
  draft_body: string;
  status: "pending_approval" | "approved" | "failed" | "dismissed" | "resolved";
  outcome_note: string | null;
  error_message?: string | null;
  created_at: string;
  resolved_at: string | null;
}

export interface NotionSyncResult {
  tool: "notion";
  status: "sent" | "simulated" | "error";
  page_url: string | null;
  title: string;
  preview_blocks: Array<{ type: string; text: string }>;
  error: string | null;
}

export interface MCPConnector {
  connector: string;
  mode: "live" | "simulated" | "plugin_ready";
  access: string;
  protocol?: string;
  transport?: string;
  description: string;
}

export interface MCPTool {
  name: string;
  description: string;
  input_keys: string[];
}

export interface MCPToolsResponse {
  server: string;
  protocol: string;
  transport: string;
  tools: MCPTool[];
  error: string | null;
}

export interface PolicyDoc {
  source_file: string;
  chunk_count: number;
  size_bytes: number;
  updated_at: string | null;
  mode: string;
}

export interface PolicyUploadResult {
  mode: string;
  source_file: string;
  replaced_file: string | null;
  pages: number;
  deleted_chunks: number;
  chunks_indexed: number;
  total_points: number;
  action: "policy_pdf_added" | "policy_pdf_updated";
}

export interface TaskTemplateCreateInput {
  task_key: string;
  title: string;
  description: string;
  phase: Phase;
  timeline_label: string;
  pillar: Pillar;
  owner_type: OwnerType;
  depends_on_key?: string | null;
  is_compliance: boolean;
  target_role: string;
  is_first_win: boolean;
  sla_days: number;
}

export interface ToastMessage {
  id: number;
  kind: "success" | "warning" | "danger" | "neutral";
  text: string;
}

export interface DemoClock {
  demo_now: string;
  offset_days: number;
}

export interface SweepSummary {
  demo_now: string;
  offset_days: number;
  qualifying_tasks_count: number;
  bundles_created: number;
  bundles_updated: number;
  escalations_created: number;
  escalations_updated: number;
}

export interface DemoClockAdvanceResponse {
  demo_now: string;
  offset_days: number;
  sweep: SweepSummary;
}

export interface QuizQuestion {
  id: string;
  type: "mcq" | "short_exact";
  prompt: string;
  options?: string[];
  correct_index?: number;
  accepted_answers?: string[];
  explanation: string;
}

export interface PublicQuizQuestion {
  id: string;
  type: "mcq" | "short_exact";
  prompt: string;
  options?: string[];
}

export interface ComplianceQuiz {
  id: number;
  policy_source: string;
  title: string;
  pass_threshold: number;
  status: "draft" | "active" | "archived";
  created_by: string;
  approved_by: string | null;
  created_at: string | null;
  approved_at: string | null;
  questions: QuizQuestion[];
}

export interface HRPoshQuizResponse {
  policy_source: string;
  draft: ComplianceQuiz | null;
  active: ComplianceQuiz | null;
  stats: {
    passed: number;
    failed: number;
    total_attempts: number;
  };
}

export interface ActivePoshQuizResponse {
  quiz: {
    id: number;
    policy_source: string;
    title: string;
    pass_threshold: number;
    status: string;
    questions: PublicQuizQuestion[];
  } | null;
  attempt_count: number;
  failed_count: number;
  passed: boolean;
  last_score: number | null;
  total: number;
}

export interface QuizSubmitResult {
  score: number;
  total: number;
  pass_threshold: number;
  passed: boolean;
  attempt_number: number;
  failed_attempts: number;
  sensitive_access_status: "LOCKED" | "UNLOCKED";
  feedback: Array<{
    id: string;
    correct: boolean;
    explanation: string;
  }>;
}

export interface DraftRoleTask {
  title: string;
  description: string;
  owner: "joiner" | "manager" | "hr";
  phase: "pre_joining" | "day_1_30" | "day_30_90";
  pillar: "Understand" | "Connect" | "Build" | "Contribute";
  due_day_offset: number;
  is_first_win: boolean;
}

export interface DraftRoleTasksResponse {
  provider: "groq_live" | "fallback_live" | "offline_fallback";
  draft_tasks: DraftRoleTask[];
}

export interface CreateJoinerResponse {
  employee: Employee & { sensitive_access_status: "LOCKED" | "UNLOCKED" };
  base_tasks: number;
  custom_tasks: number;
  total_tasks: number;
}

