import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Eye,
  EyeOff,
  FileText,
  Lock,
  Mail,
  RefreshCw,
  Unlock,
  X,
} from "lucide-react";
import { ApiError, api } from "../api";
import { formatIST, formatLabel } from "../utils/format";
import { buildManagerPlanPrompt, getMultiEmployeeFocusTasks } from "../utils/priority";
import { TodaysFocusCard } from "./TodaysFocusCard";
import type {
  AIReview,
  Dashboard,
  Employee,
  EmployeeSummary,
  NotionSyncResult,
  TaskItem,
  TaskStatus,
  ToastMessage,
} from "../types";

interface ManagerViewProps {
  currentUser: Employee;
  onToast: (kind: ToastMessage["kind"], text: string) => void;
  onOpenCopilot: () => void;
  onPlanWithCopilot: (promptText: string) => void;
  onDataChanged: () => void;
  refreshTick?: number;
}

const RISK_BADGE: Record<string, string> = {
  critical: "rw-badge rw-badge-danger",
  high: "rw-badge rw-badge-danger",
  medium: "rw-badge rw-badge-warning",
  low: "rw-badge rw-badge-success",
};

export function ManagerView({
  currentUser,
  onToast,
  onOpenCopilot,
  onPlanWithCopilot,
  onDataChanged,
  refreshTick,
}: ManagerViewProps) {
  const [reports, setReports] = useState<EmployeeSummary[]>([]);
  const [reportDashboards, setReportDashboards] = useState<Dashboard[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedEmpId, setSelectedEmpId] = useState<string | null>(null);
  const [detail, setDetail] = useState<Dashboard | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  // Task feedback edits keyed by task id
  const [noteDrafts, setNoteDrafts] = useState<Record<number, string>>({});
  const [statusDrafts, setStatusDrafts] = useState<Record<number, TaskStatus>>({});
  const [savingTaskId, setSavingTaskId] = useState<number | null>(null);
  const [taskError, setTaskError] = useState<string | null>(null);

  // AI review, nudge & notion sync state
  const [reviewingId, setReviewingId] = useState<string | null>(null);
  const [review, setReview] = useState<AIReview | null>(null);
  const [showMaskedPrompt, setShowMaskedPrompt] = useState(false);

  const [nudgingId, setNudgingId] = useState<string | null>(null);

  const [syncingId, setSyncingId] = useState<string | null>(null);
  const [notionResult, setNotionResult] = useState<NotionSyncResult | null>(null);
  const [notionTarget, setNotionTarget] = useState<{ id: string; name: string } | null>(null);
  const [notionNote, setNotionNote] = useState("");
  const [showAllActivity, setShowAllActivity] = useState(false);

  const loadReports = async () => {
    setLoading(true);
    try {
      const list = await api.getEmployees(currentUser.id);
      setReports(list);
      const dashboards = await Promise.all(
        list.map((r) => api.getDashboard(r.employee.id, currentUser.id))
      );
      setReportDashboards(dashboards);
      if (list.length > 0 && (!selectedEmpId || !list.some((r) => r.employee.id === selectedEmpId))) {
        setSelectedEmpId(list[0].employee.id);
      }
    } catch (err) {
      const msg = err instanceof ApiError ? `${err.status}: ${err.message}` : "Failed to load reports";
      onToast("danger", msg);
    } finally {
      setLoading(false);
    }
  };

  const loadDetail = async (empId: string) => {
    setDetailLoading(true);
    try {
      const d = await api.getDashboard(empId, currentUser.id);
      setDetail(d);
      const notes: Record<number, string> = {};
      const statuses: Record<number, TaskStatus> = {};
      for (const t of d.tasks) {
        notes[t.id] = t.feedback_note || "";
        statuses[t.id] = t.status;
      }
      setNoteDrafts(notes);
      setStatusDrafts(statuses);
    } catch (err) {
      const msg = err instanceof ApiError ? `${err.status}: ${err.message}` : "Failed to load joiner detail";
      onToast("danger", msg);
    } finally {
      setDetailLoading(false);
    }
  };

  useEffect(() => {
    setReview(null);
    setNotionResult(null);
    setSelectedEmpId(null);
    void loadReports();
  }, [currentUser.id]);

  useEffect(() => {
    if (refreshTick === undefined || refreshTick === 0) return;
    void loadReports();
    if (selectedEmpId) {
      void loadDetail(selectedEmpId);
    }
  }, [refreshTick]);

  useEffect(() => {
    setShowAllActivity(false);
    if (selectedEmpId) {
      void loadDetail(selectedEmpId);
    }
  }, [selectedEmpId]);

  const stats = useMemo(() => {
    // Match backend/scoring.py compute_manager_load: count ALL incomplete company-owned overdue tasks
    const overdueCompany = reportDashboards.reduce(
      (sum, d) =>
        sum +
        d.tasks.filter(
          (t) => t.owner_type !== "joiner" && t.status !== "completed" && t.overdue_days > 0
        ).length,
      0
    );
    const totalBlockers = reports.reduce(
      (sum, r) => sum + r.metrics.critical_path_blockers.length,
      0
    );
    const avgHealth =
      reports.length > 0
        ? Math.round(reports.reduce((s, r) => s + r.metrics.health_score, 0) / reports.length)
        : 0;
    const loadLabel = overdueCompany >= 2 ? "High" : overdueCompany === 1 ? "Moderate" : "Balanced";
    return { overdueCompany, totalBlockers, avgHealth, loadLabel };
  }, [reports, reportDashboards]);

  const managerTasks = useMemo(() => {
    if (!detail) return [];
    const filtered = detail.tasks.filter(
      (t) => t.owner_type === "manager" || (t.status !== "completed" && t.overdue_days > 0)
    );
    const bucketOf = (t: TaskItem): number => {
      if (t.status !== "completed" && t.overdue_days > 0) return 0; // Overdue
      if (t.status === "in_progress") return 1; // In Progress
      if (t.status !== "completed") return 2; // Not Started / Pending
      return 3; // Completed
    };
    return [...filtered].sort((a, b) => {
      const ba = bucketOf(a);
      const bb = bucketOf(b);
      if (ba !== bb) return ba - bb;
      if (ba === 3) return b.due_date.localeCompare(a.due_date); // Completed: latest first
      return a.due_date.localeCompare(b.due_date); // Active/pending: earliest/soonest first
    });
  }, [detail]);

  const managerFocusItems = useMemo(
    () => getMultiEmployeeFocusTasks(reportDashboards, "manager", 3),
    [reportDashboards]
  );

  const taskTitleByKey = useMemo(() => {
    const map = new Map<string, string>();
    if (!detail) return map;
    for (const t of detail.tasks) {
      map.set(t.task_key, t.title);
    }
    return map;
  }, [detail]);

  const handleSaveTask = async (task: TaskItem) => {
    setSavingTaskId(task.id);
    setTaskError(null);
    try {
      const updated = await api.patchTask(
        task.id,
        {
          status: statusDrafts[task.id] ?? task.status,
          feedback_note: noteDrafts[task.id] ?? "",
        },
        currentUser.id
      );
      setDetail(updated);
      await loadReports();
      onDataChanged();
      onToast("success", `Saved update for "${task.title}"`);
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Task update failed";
      setTaskError(msg);
      // Revert draft status to actual saved status on error (e.g., 409 dependency block)
      setStatusDrafts((prev) => ({ ...prev, [task.id]: task.status }));
      onToast("danger", msg);
    } finally {
      setSavingTaskId(null);
    }
  };

  const handleRunReview = async (empId: string) => {
    setReviewingId(empId);
    setSelectedEmpId(empId);
    setShowMaskedPrompt(false);
    try {
      const res = await api.runAIReview(empId, currentUser.id);
      setReview(res);
      onToast("success", `AI review queued (#${res.action_id}) · ${res.risk_level} risk`);
    } catch (err) {
      const msg = err instanceof ApiError ? `${err.status}: ${err.message}` : "AI review failed";
      onToast("danger", msg);
    } finally {
      setReviewingId(null);
    }
  };

  const handleNudgeJoiner = async (empId: string, empName: string) => {
    setNudgingId(empId);
    try {
      const res = await api.nudgeJoiner(empId, currentUser.id);
      if (res.status === "skipped") {
        onToast("neutral", res.message || `No pending joiner-owned tasks for ${empName}`);
      } else {
        onToast("success", res.message || `Joiner nudge queued for ${empName}`);
      }
    } catch (err) {
      const msg = err instanceof ApiError ? `${err.status}: ${err.message}` : "Nudge failed";
      onToast("danger", msg);
    } finally {
      setNudgingId(null);
    }
  };

  const openNotionModal = (empId: string, empName: string) => {
    setNotionTarget({ id: empId, name: empName });
    setNotionNote("");
  };

  const handleSyncNotion = async () => {
    if (!notionTarget) return;
    const empId = notionTarget.id;
    setSyncingId(empId);
    try {
      const res = await api.syncBriefToNotion(empId, currentUser.id, notionNote);
      setNotionResult(res);
      setNotionTarget(null);
      setNotionNote("");
      if (selectedEmpId === empId) {
        await loadDetail(empId);
      }
      onToast(
        "success",
        res.status === "sent" ? "Synced brief to Notion" : "Notion brief simulated (no API key)"
      );
    } catch (err) {
      const msg = err instanceof ApiError ? `${err.status}: ${err.message}` : "Notion sync failed";
      onToast("danger", msg);
    } finally {
      setSyncingId(null);
    }
  };

  if (loading) {
    return <div className="rw-card h-40 animate-pulse bg-[#F5F5F4]" />;
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <span className="rw-badge">Hiring Manager</span>
            <span className="rw-badge rw-badge-accent">{currentUser.entity}</span>
          </div>
          <h1 className="text-[24px] font-semibold tracking-[-0.02em] text-[#1C1917]">
            {currentUser.name}'s Cohort
          </h1>
          <p className="text-[13.5px] text-[#57534E]">
            Track two-sided ownership, clear manager blockers, and draft grounded check-ins.
          </p>
        </div>
      </section>

      {/* Summary Strip */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rw-card">
          <div className="text-[12px] font-medium text-[#78716C]">Direct Reports</div>
          <div className="mt-2 text-[28px] font-semibold tracking-[-0.02em] text-[#1C1917] rw-tabular">
            {reports.length}
          </div>
        </div>
        <div className="rw-card">
          <div className="text-[12px] font-medium text-[#78716C]">Overdue Company Tasks</div>
          <div className="mt-2 text-[28px] font-semibold tracking-[-0.02em] text-[#1C1917] rw-tabular">
            {stats.overdueCompany}
          </div>
        </div>
        <div className="rw-card">
          <div className="text-[12px] font-medium text-[#78716C]">Manager Load Score</div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-[28px] font-semibold tracking-[-0.02em] text-[#1C1917]">
              {stats.loadLabel}
            </span>
            <span className="text-[12px] text-[#78716C] rw-tabular">
              avg health {stats.avgHealth}
            </span>
          </div>
        </div>
        <div className="rw-card">
          <div className="text-[12px] font-medium text-[#78716C]">Critical-Path Blockers</div>
          <div className="mt-2 text-[28px] font-semibold tracking-[-0.02em] text-[#1C1917] rw-tabular">
            {stats.totalBlockers}
          </div>
        </div>
      </section>

      {/* Today's Focus — Manager-Owned Unblocked Actions */}
      <TodaysFocusCard
        items={managerFocusItems}
        subtitle="Top unblocked manager-owned tasks across your direct reports"
        showEmployeeName
        onOpenCopilot={onOpenCopilot}
        onPlanWithCopilot={() => onPlanWithCopilot(buildManagerPlanPrompt(managerFocusItems))}
      />

      {/* Direct Reports Table */}
      <section className="rw-card p-0 overflow-hidden">
        <div className="flex items-center justify-between border-b border-[#E7E5E4] px-6 py-4">
          <h2 className="text-[15px] font-semibold text-[#1C1917]">Assigned New Joiners</h2>
          <span className="text-[12px] text-[#78716C]">Click a row to manage tasks</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-[13px]">
            <thead className="border-b border-[#E7E5E4] bg-[#FAFAF9] text-[11.5px] font-medium text-[#78716C]">
              <tr>
                <th className="px-6 py-3">Joiner</th>
                <th className="px-4 py-3">Two-Sided Score</th>
                <th className="px-4 py-3">Sensitive Access</th>
                <th className="px-4 py-3">First Win</th>
                <th className="px-6 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E7E5E4]">
              {reports.map((r) => {
                const isSelected = r.employee.id === selectedEmpId;
                const locked = r.metrics.sensitive_access_status === "LOCKED";
                return (
                  <tr
                    key={r.employee.id}
                    onClick={() => setSelectedEmpId(r.employee.id)}
                    className={
                      isSelected
                        ? "cursor-pointer bg-[#FAFAF9]"
                        : "cursor-pointer hover:bg-[#FAFAF9]/60"
                    }
                  >
                    <td className="px-6 py-4">
                      <div className="font-medium text-[#1C1917]">{r.employee.name}</div>
                      <div className="text-[12px] text-[#78716C]">
                        {r.employee.designation} · {r.employee.entity}
                      </div>
                    </td>
                    <td className="px-4 py-4 rw-tabular">
                      <div className="text-[#1C1917] font-medium">
                        Joiner {r.metrics.joiner_output_pct}%
                      </div>
                      <div className="text-[12px] text-[#78716C]">
                        Company {r.metrics.company_delivery_pct}%
                      </div>
                    </td>
                    <td className="px-4 py-4">
                      <span className={locked ? "rw-badge rw-badge-danger" : "rw-badge rw-badge-success"}>
                        {locked ? <Lock className="h-3 w-3" /> : <Unlock className="h-3 w-3" />}
                        {r.metrics.sensitive_access_status}
                      </span>
                    </td>
                    <td className="px-4 py-4 rw-tabular text-[#57534E]">
                      {r.metrics.days_to_first_win !== null ? `${r.metrics.days_to_first_win}d` : "—"}{" "}
                      <span className="text-[11.5px] text-[#78716C]">
                        ({r.metrics.first_win_completed ? "done" : "elapsed"})
                      </span>
                    </td>
                    <td className="px-6 py-4 text-right" onClick={(e) => e.stopPropagation()}>
                      <div className="inline-flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => handleRunReview(r.employee.id)}
                          disabled={reviewingId === r.employee.id}
                          className="rw-btn-primary"
                        >
                          <RefreshCw
                            className={`h-3.5 w-3.5 ${
                              reviewingId === r.employee.id ? "animate-spin" : ""
                            }`}
                          />
                          Run AI Review
                        </button>
                        <button
                          type="button"
                          onClick={() => openNotionModal(r.employee.id, r.employee.name)}
                          disabled={syncingId === r.employee.id}
                          className="rw-btn-ghost"
                        >
                          <FileText className="h-3.5 w-3.5 text-[#57534E]" />
                          {syncingId === r.employee.id ? "Syncing…" : "Sync Brief to Notion"}
                        </button>
                        <button
                          type="button"
                          onClick={() => handleNudgeJoiner(r.employee.id, r.employee.name)}
                          disabled={nudgingId === r.employee.id}
                          className="rw-btn-ghost"
                        >
                          <Mail className="h-3.5 w-3.5 text-[#57534E]" />
                          {nudgingId === r.employee.id ? "Drafting…" : "Nudge Joiner"}
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      {/* AI Review Panel */}
      {review && (
        <section className="rw-card space-y-5">
          <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#E7E5E4] pb-4">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-[15px] font-semibold text-[#1C1917]">
                  AI Review Output
                </h2>
                <span className={RISK_BADGE[review.risk_level] || "rw-badge"}>
                  {review.risk_level} risk
                </span>
                <span className="rw-badge">
                  Primary owner: <strong className="ml-1">{formatLabel(review.primary_blocker_owner)}</strong>
                </span>
                <span className="rw-badge">{review.mode}</span>
              </div>
              <p className="text-[12px] text-[#78716C] rw-tabular">
                Queued for HR approval as Action #{review.action_id} · Orchestration:{" "}
                {review.orchestration}
              </p>
            </div>

            <button
              type="button"
              onClick={() => setShowMaskedPrompt((v) => !v)}
              className="rw-btn-ghost"
            >
              {showMaskedPrompt ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
              <span>{showMaskedPrompt ? "Hide Masked Prompt" : "View Masked Prompt"}</span>
            </button>
          </div>

          <p className="text-[14px] text-[#1C1917] leading-relaxed">{review.executive_summary}</p>

          {showMaskedPrompt && (
            <div className="rounded-lg border border-[#E7E5E4] bg-[#FAFAF9] p-4">
              <div className="mb-1.5 flex items-center justify-between text-[11.5px] font-medium text-[#78716C]">
                <span>PII-Masked Prompt Sent to Groq</span>
                <span className="rw-badge rw-badge-success">
                  pii_masked: {String(review.pii_masked)}
                </span>
              </div>
              <pre className="whitespace-pre-wrap font-mono text-[11.5px] text-[#57534E]">
                {review.masked_prompt_preview}
              </pre>
            </div>
          )}

          <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
            <div className="space-y-2">
              <h3 className="text-[12px] font-semibold uppercase tracking-[0.04em] text-[#78716C]">
                Evidence Signals
              </h3>
              <ul className="space-y-1.5 text-[13px] text-[#57534E]">
                {review.evidence_signals.map((sig, i) => (
                  <li key={i} className="flex gap-2">
                    <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[#C2410C]" />
                    <span>{sig}</span>
                  </li>
                ))}
              </ul>
            </div>

            <div className="space-y-2">
              <h3 className="text-[12px] font-semibold uppercase tracking-[0.04em] text-[#78716C]">
                Parallel Workflow Trace (4 Executors → 1 LLM)
              </h3>
              <ul className="divide-y divide-[#E7E5E4] rounded-lg border border-[#E7E5E4]">
                {review.agent_trace.map((step) => (
                  <li key={step.agent} className="flex items-start justify-between gap-3 px-3 py-2">
                    <div className="min-w-0">
                      <div className="font-mono text-[11.5px] font-medium text-[#1C1917]">
                        {step.agent}
                      </div>
                      <div className="text-[11.5px] text-[#78716C]">{step.summary}</div>
                    </div>
                    <span className="shrink-0 text-[11.5px] font-medium text-[#57534E] rw-tabular">
                      {step.latency_ms}ms
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          </div>

          {review.citations.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 border-t border-[#E7E5E4] pt-4 text-[12px]">
              <span className="text-[#78716C]">Policy Citations:</span>
              {review.citations.map((c, idx) => (
                <span key={idx} className="rw-badge rw-tabular">
                  {c.source_file} · p.{c.page}
                </span>
              ))}
            </div>
          )}
        </section>
      )}

      {/* Notion Sync Result */}
      {notionResult && (
        <section className="rw-card space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <FileText className="h-4 w-4 text-[#57534E]" />
              <span className="text-[14px] font-semibold text-[#1C1917]">
                {notionResult.title}
              </span>
            </div>
            <span
              className={
                notionResult.status === "sent"
                  ? "rw-badge rw-badge-success"
                  : "rw-badge rw-badge-warning"
              }
            >
              Notion: {notionResult.status}
            </span>
          </div>
          {notionResult.page_url && (
            <a
              href={notionResult.page_url}
              target="_blank"
              rel="noreferrer"
              className="text-[12.5px] font-medium text-[#C2410C] underline"
            >
              Open Notion page
            </a>
          )}
          <ul className="space-y-1 text-[12.5px] text-[#57534E]">
            {notionResult.preview_blocks.slice(0, 6).map((b, idx) => (
              <li key={idx}>
                <span className="font-medium text-[#1C1917]">{b.type}:</span> {b.text}
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* Inline Manager Task Completion */}
      {detail && (
        <section className="rw-card p-0 overflow-hidden">
          <div className="flex items-center justify-between border-b border-[#E7E5E4] px-6 py-4">
            <div>
              <h2 className="text-[15px] font-semibold text-[#1C1917]">
                Tasks & Feedback — {detail.employee.name}
              </h2>
              <p className="text-[12px] text-[#78716C]">
                Update manager-owned or overdue tasks inline. Changes reflect live across all views.
              </p>
            </div>
            {detailLoading && <span className="text-[12px] text-[#78716C]">Refreshing…</span>}
          </div>

          {taskError && (
            <div className="mx-6 mt-4 flex items-start justify-between gap-3 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-[12.5px] font-medium text-[#991B1B]">
              <div className="flex items-start gap-2">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                <span>{taskError}</span>
              </div>
              <button
                type="button"
                onClick={() => setTaskError(null)}
                className="shrink-0 text-[#991B1B] hover:opacity-75"
                aria-label="Dismiss task error"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          )}

          {managerTasks.length === 0 ? (
            <div className="px-6 py-6 text-[13px] text-[#78716C]">
              No pending manager-owned or overdue tasks.
            </div>
          ) : (
            <ul className="divide-y divide-[#E7E5E4]">
              {managerTasks.map((task) => (
                <li key={task.id} className="space-y-3 px-6 py-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[13.5px] font-medium text-[#1C1917]">
                        {task.title}
                      </span>
                      <span className="rw-badge">{formatLabel(task.owner_type)}</span>
                      {task.overdue_days > 0 && task.status !== "completed" && (
                        <span className="rw-badge rw-badge-danger rw-tabular">
                          <AlertTriangle className="h-3 w-3" />
                          Overdue {task.overdue_days}d
                        </span>
                      )}
                    </div>
                    <span className="text-[12px] text-[#78716C] rw-tabular">
                      Due {task.due_date}
                    </span>
                  </div>

                  <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                    <select
                      value={statusDrafts[task.id] ?? task.status}
                      onChange={(e) =>
                        setStatusDrafts((prev) => ({
                          ...prev,
                          [task.id]: e.target.value as TaskStatus,
                        }))
                      }
                      className="rw-input sm:w-40"
                    >
                      <option value="not_started">Not Started</option>
                      <option value="in_progress">In Progress</option>
                      <option
                        value="completed"
                        disabled={task.is_blocked && task.status !== "completed"}
                      >
                        Completed
                      </option>
                    </select>
                    <input
                      type="text"
                      value={noteDrafts[task.id] ?? ""}
                      onChange={(e) =>
                        setNoteDrafts((prev) => ({ ...prev, [task.id]: e.target.value }))
                      }
                      placeholder="Short feedback note (visible to joiner & HR)…"
                      className="rw-input flex-1"
                    />
                    <button
                      type="button"
                      onClick={() => handleSaveTask(task)}
                      disabled={savingTaskId === task.id}
                      className="rw-btn-ghost"
                    >
                      {savingTaskId === task.id ? "Saving…" : "Save Update"}
                    </button>
                  </div>
                  {task.is_blocked && task.status !== "completed" && task.depends_on_key && (
                    <p className="text-[11.5px] text-[#92400E]">
                      Blocked until {taskTitleByKey.get(task.depends_on_key) ?? task.depends_on_key} is done
                    </p>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {/* Recent Activity — Selected Joiner (includes manager-visible manual_note entries) */}
      {detail && (
        <section className="rw-card space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-[14px] font-semibold text-[#1C1917]">
              Recent Activity — {detail.employee.name}
            </h3>
            {detail.recent_events.length > 5 && (
              <button
                type="button"
                onClick={() => setShowAllActivity((v) => !v)}
                className="text-[12px] font-medium text-[#57534E] hover:text-[#1C1917]"
              >
                {showAllActivity ? "Show less" : `Show all (${detail.recent_events.length})`}
              </button>
            )}
          </div>
          {(() => {
            const parseUtc = (iso: string) => {
              const t = iso.trim();
              const hasTz = /(?:Z|[+-]\d{2}:\d{2})$/i.test(t);
              return new Date(hasTz ? t : `${t.replace(" ", "T")}Z`).getTime() || 0;
            };
            const sorted = [...detail.recent_events].sort(
              (a, b) => parseUtc(b.created_at) - parseUtc(a.created_at)
            );
            const visible = showAllActivity ? sorted : sorted.slice(0, 5);
            if (visible.length === 0) {
              return <p className="text-[12.5px] text-[#78716C]">No recent activity yet.</p>;
            }
            return (
              <ul className="space-y-3">
                {visible.map((ev) => (
                  <li key={ev.id} className="space-y-0.5 text-[12.5px]">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-[#1C1917]">{ev.title}</p>
                      {ev.event_type === "manual_note" && (
                        <span className="rw-badge">Internal Note</span>
                      )}
                    </div>
                    <p className="text-[11px] text-[#78716C] rw-tabular">
                      {formatIST(ev.created_at)}
                    </p>
                  </li>
                ))}
              </ul>
            );
          })()}
        </section>
      )}

      {/* Experience Surveys — confidential comments redacted for managers */}
      {detail && detail.surveys.length > 0 && (
        <section className="rw-card space-y-3">
          <h3 className="text-[14px] font-semibold text-[#1C1917]">
            Experience Surveys — {detail.employee.name}
          </h3>
          <ul className="divide-y divide-[#E7E5E4]">
            {detail.surveys.map((s) => {
              const isRedacted = Boolean(s.redacted) || s.score === null;
              const label = s.survey_type === "day_30" ? "Day-30" : "Day-90";
              return (
                <li key={s.id} className="space-y-1 py-2.5 text-[12.5px]">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      {isRedacted ? (
                        <span className="text-[12.5px] font-medium text-[#57534E]">
                          {label} Survey · Submitted (under confidential HR review)
                        </span>
                      ) : (
                        <>
                          <span className="font-medium text-[#1C1917]">
                            {label} Survey
                          </span>
                          <span
                            className={
                              s.score! === 3
                                ? "rw-badge rw-badge-warning rw-tabular"
                                : "rw-badge rw-badge-success rw-tabular"
                            }
                          >
                            {s.score}/5
                          </span>
                        </>
                      )}
                    </div>
                    <span className="text-[11px] text-[#78716C] rw-tabular">
                      {formatIST(s.submitted_at)}
                    </span>
                  </div>
                  {!isRedacted && s.comment && (
                    <p className="text-[12px] text-[#57534E]">{s.comment}</p>
                  )}
                </li>
              );
            })}
          </ul>
        </section>
      )}

      {/* Notion Sync Optional Note Modal */}
      {notionTarget && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#1C1917]/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label={`Sync Brief to Notion — ${notionTarget.name}`}
        >
          <div className="w-full max-w-lg rounded-xl border border-[#E7E5E4] bg-[#FFFFFF]">
            <div className="flex items-center justify-between border-b border-[#E7E5E4] px-6 py-4">
              <h2 className="text-[15px] font-semibold text-[#1C1917]">
                Sync Brief to Notion — {notionTarget.name}
              </h2>
              <button
                type="button"
                onClick={() => setNotionTarget(null)}
                disabled={syncingId === notionTarget.id}
                className="rw-btn-ghost p-1.5"
                aria-label="Close modal"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="p-6">
              <textarea
                rows={4}
                value={notionNote}
                onChange={(e) => setNotionNote(e.target.value)}
                placeholder="Add an optional HR/manager note (saved to DB and preserved on future syncs)..."
                className="rw-input w-full resize-none"
              />
            </div>
            <div className="flex items-center justify-end gap-2 border-t border-[#E7E5E4] px-6 py-3">
              <button
                type="button"
                onClick={() => setNotionTarget(null)}
                disabled={syncingId === notionTarget.id}
                className="rw-btn-ghost"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleSyncNotion}
                disabled={syncingId === notionTarget.id}
                className="rw-btn-primary"
              >
                {syncingId === notionTarget.id ? "Syncing…" : "Sync to Notion"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

