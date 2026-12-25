import type {
  AIReview,
  ActionQueueItem,
  ActivePoshQuizResponse,
  AuditLog,
  BundledDigest,
  ComplianceQuiz,
  CopilotResponse,
  CreateJoinerResponse,
  DSARExport,
  Dashboard,
  DemoClock,
  DemoClockAdvanceResponse,
  DraftRoleTask,
  DraftRoleTasksResponse,
  Employee,
  EmployeeSummary,
  HRPoshQuizResponse,
  HROverview,
  MCPConnector,
  MCPToolsResponse,
  NotionSyncResult,
  PolicyDoc,
  PolicyUploadResult,
  QuizQuestion,
  QuizSubmitResult,
  Survey,
  SurveyType,
  SweepSummary,
  TaskStatus,
  TaskTemplateCreateInput,
} from "./types";

export const API_BASE_URL =
  import.meta.env.VITE_API_URL !== undefined
    ? String(import.meta.env.VITE_API_URL)
    : "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit & { userId?: string } = {}
): Promise<T> {
  const { userId, headers, ...rest } = options;
  const reqHeaders: Record<string, string> = {
    "Content-Type": "application/json",
    ...(headers as Record<string, string> | undefined),
  };
  if (userId) {
    reqHeaders["x-demo-user-id"] = userId;
  }

  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, {
      ...rest,
      headers: reqHeaders,
    });
  } catch {
    throw new ApiError(0, `Cannot reach backend at ${API_BASE_URL}. Is FastAPI running?`);
  }

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) {
        message = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
      }
    } catch {
      // Keep default message
    }
    throw new ApiError(res.status, message);
  }

  return res.json() as Promise<T>;
}

export const api = {
  getDemoUsers: () => apiFetch<Employee[]>("/api/demo-users"),

  getEmployees: (userId: string) =>
    apiFetch<EmployeeSummary[]>("/api/employees", { userId }),

  getDashboard: (employeeId: string, userId: string) =>
    apiFetch<Dashboard>(`/api/employees/${employeeId}/dashboard`, { userId }),

  patchTask: (
    taskId: number,
    payload: { status?: TaskStatus; feedback_note?: string },
    userId: string
  ) =>
    apiFetch<Dashboard>(`/api/tasks/${taskId}`, {
      method: "PATCH",
      userId,
      body: JSON.stringify(payload),
    }),

  submitSurvey: (
    payload: { employee_id?: string; survey_type: SurveyType; score: number; comment?: string },
    userId: string
  ) =>
    apiFetch<Survey>("/api/surveys", {
      method: "POST",
      userId,
      body: JSON.stringify(payload),
    }),

  exportMyData: (employeeId: string, userId: string) =>
    apiFetch<DSARExport>(`/api/employees/${employeeId}/my-data`, { userId }),

  getHROverview: (userId: string) =>
    apiFetch<HROverview>("/api/hr/overview", { userId }),

  getAuditLogs: (userId: string) =>
    apiFetch<AuditLog[]>("/api/hr/audit-logs", { userId }),

  createTaskTemplate: (payload: TaskTemplateCreateInput, userId: string) =>
    apiFetch<{
      task_key: string;
      title: string;
      target_role: string;
      assigned_employee_ids: string[];
    }>("/api/tasks/template", {
      method: "POST",
      userId,
      body: JSON.stringify(payload),
    }),

  runAIReview: (employeeId: string, userId: string) =>
    apiFetch<AIReview>(`/api/ai/review/${employeeId}`, {
      method: "POST",
      userId,
    }),

  runBundledDigest: (managerId: string, userId: string) =>
    apiFetch<BundledDigest>(`/api/ai/digest/${managerId}`, {
      method: "POST",
      userId,
    }),

  nudgeJoiner: (employeeId: string, userId: string) =>
    apiFetch<{
      status: "queued" | "skipped";
      action_id?: number;
      priority?: "critical" | "normal";
      pending_count?: number;
      message?: string;
    }>(`/api/ai/nudge-joiner/${employeeId}`, {
      method: "POST",
      userId,
    }),

  askCopilot: (payload: { question: string; employee_id?: string | null }, userId: string) =>
    apiFetch<CopilotResponse>("/api/ai/copilot", {
      method: "POST",
      userId,
      body: JSON.stringify(payload),
    }),

  getActionQueue: (userId: string) =>
    apiFetch<ActionQueueItem[]>("/api/action-queue", { userId }),

  approveAction: (actionId: number, userId: string) =>
    apiFetch<{ action: ActionQueueItem; mcp_result: { status: string; error: string | null } }>(
      `/api/action-queue/${actionId}/approve`,
      { method: "POST", userId }
    ),

  dismissAction: (actionId: number, userId: string) =>
    apiFetch<{ action: ActionQueueItem }>(`/api/action-queue/${actionId}/dismiss`, {
      method: "POST",
      userId,
    }),

  syncBriefToNotion: (employeeId: string, userId: string, note?: string) => {
    const trimmed = note?.trim();
    return apiFetch<NotionSyncResult>(`/api/briefs/${employeeId}/sync-notion`, {
      method: "POST",
      userId,
      ...(trimmed ? { body: JSON.stringify({ note: trimmed }) } : {}),
    });
  },

  getMCPStatus: (userId: string) =>
    apiFetch<MCPConnector[]>("/api/mcp/status", { userId }),

  getMCPTools: (userId: string) =>
    apiFetch<MCPToolsResponse>("/api/mcp/tools", { userId }),

  getDemoClock: (userId: string) =>
    apiFetch<DemoClock>("/api/hr/demo-clock", { userId }),

  advanceDemoClock: (userId: string, days = 2) =>
    apiFetch<DemoClockAdvanceResponse>("/api/hr/demo-clock/advance", {
      method: "POST",
      userId,
      body: JSON.stringify({ days }),
    }),

  resetDemoClock: (userId: string) =>
    apiFetch<DemoClock>("/api/hr/demo-clock/reset", {
      method: "POST",
      userId,
    }),

  runOverdueSweep: (userId: string) =>
    apiFetch<SweepSummary>("/api/hr/sweep", {
      method: "POST",
      userId,
    }),

  getHRPoshQuiz: (userId: string) =>
    apiFetch<HRPoshQuizResponse>("/api/hr/posh-quiz", { userId }),

  generatePoshQuizDraft: (userId: string) =>
    apiFetch<{ quiz: ComplianceQuiz; mode: string }>("/api/hr/posh-quiz/generate", {
      method: "POST",
      userId,
    }),

  approvePoshQuiz: (quizId: number, userId: string, questions?: QuizQuestion[]) =>
    apiFetch<{ quiz: ComplianceQuiz }>(`/api/hr/posh-quiz/${quizId}/approve`, {
      method: "POST",
      userId,
      body: JSON.stringify(questions ? { questions } : {}),
    }),

  getActivePoshQuiz: (userId: string) =>
    apiFetch<ActivePoshQuizResponse>("/api/posh-quiz/active", { userId }),

  submitPoshQuiz: (quizId: number, answers: Record<string, string | number>, userId: string) =>
    apiFetch<QuizSubmitResult>("/api/posh-quiz/submit", {
      method: "POST",
      userId,
      body: JSON.stringify({ quiz_id: quizId, answers }),
    }),

  draftJoinerRoleTasks: (
    payload: { role_title: string; department: string; entity: string },
    userId: string
  ) =>
    apiFetch<DraftRoleTasksResponse>("/api/hr/joiners/draft-tasks", {
      method: "POST",
      userId,
      body: JSON.stringify(payload),
    }),

  createJoiner: (
    payload: {
      name: string;
      role_title: string;
      department: string;
      entity: string;
      manager_id: string;
      joining_date: string;
      approved_tasks: DraftRoleTask[];
    },
    userId: string
  ) =>
    apiFetch<CreateJoinerResponse>("/api/hr/joiners", {
      method: "POST",
      userId,
      body: JSON.stringify(payload),
    }),

  getPolicies: (userId: string) =>
    apiFetch<PolicyDoc[]>("/api/hr/policies", { userId }),

  uploadPolicyPdf: async (
    file: File,
    userId: string,
    replaceSourceFile?: string
  ): Promise<PolicyUploadResult> => {
    const form = new FormData();
    form.append("file", file);
    if (replaceSourceFile) {
      form.append("replace_source_file", replaceSourceFile);
    }
    let res: Response;
    try {
      res = await fetch(`${API_BASE_URL}/api/hr/policies/upload`, {
        method: "POST",
        headers: { "x-demo-user-id": userId },
        body: form,
      });
    } catch {
      throw new ApiError(0, `Cannot reach backend at ${API_BASE_URL}. Is FastAPI running?`);
    }
    if (!res.ok) {
      let message = `Upload failed (${res.status})`;
      try {
        const body = await res.json();
        if (body?.detail) {
          message = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
        }
      } catch {
        // Keep default message
      }
      throw new ApiError(res.status, message);
    }
    return res.json() as Promise<PolicyUploadResult>;
  },
};

