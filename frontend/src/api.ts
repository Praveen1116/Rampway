import type {
  AIReview,
  ActionQueueItem,
  AuditLog,
  BundledDigest,
  CopilotResponse,
  DSARExport,
  Dashboard,
  DemoClock,
  DemoClockAdvanceResponse,
  Employee,
  EmployeeSummary,
  HROverview,
  MCPConnector,
  MCPToolsResponse,
  NotionSyncResult,
  PolicyDoc,
  PolicyUploadResult,
  Survey,
  SurveyType,
  SweepSummary,
  TaskStatus,
  TaskTemplateCreateInput,
} from "./types";

export const API_BASE_URL = (import.meta.env.VITE_API_URL as string | undefined) || "http://localhost:8000";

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

  getMCPStatus: () => apiFetch<MCPConnector[]>("/api/mcp/status"),

  getMCPTools: () => apiFetch<MCPToolsResponse>("/api/mcp/tools"),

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

