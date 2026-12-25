import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  Download,
  FileJson,
  Lock,
  Unlock,
  X,
} from "lucide-react";
import { ApiError, api } from "../api";
import { formatIST, formatLabel } from "../utils/format";
import { buildJoinerPlanPrompt, getTodaysFocusTasks } from "../utils/priority";
import { TodaysFocusCard } from "./TodaysFocusCard";
import type {
  ActivePoshQuizResponse,
  DSARExport,
  Dashboard,
  Employee,
  Phase,
  Pillar,
  QuizSubmitResult,
  SurveyType,
  TaskItem,
  TaskStatus,
  ToastMessage,
} from "../types";

interface JoinerViewProps {
  currentUser: Employee;
  onToast: (kind: ToastMessage["kind"], text: string) => void;
  onOpenCopilot: () => void;
  onPlanWithCopilot: (promptText: string) => void;
  onDataChanged: () => void;
}

const PHASE_META: Array<{ key: Phase; label: string; sub: string }> = [
  { key: "pre_joining", label: "Pre-Joining", sub: "Documentation, manager briefing & readiness" },
  { key: "onboarding", label: "Day 1–30", sub: "Essentials, POSH & PII, systems, training & first win" },
  { key: "post_onboarding", label: "Day 30–90", sub: "Surveys, skip-level alignment & 90-day milestone" },
];

const PILLARS: Array<{ key: "all" | Pillar; label: string }> = [
  { key: "all", label: "All" },
  { key: "understand", label: "Understand" },
  { key: "connect", label: "Connect" },
  { key: "build", label: "Build" },
  { key: "contribute", label: "Contribute" },
];

const STATUS_BADGE: Record<TaskStatus, string> = {
  completed: "rw-badge rw-badge-success",
  in_progress: "rw-badge rw-badge-warning",
  not_started: "rw-badge",
};

const ENTITIES = ["Snapdeal", "Unicommerce / Shipway", "Stellaro / Rangita"];

function isEntityActive(bridgeLabel: string, entity: string): boolean {
  return bridgeLabel.toLowerCase().includes(entity.toLowerCase());
}

export function JoinerView({
  currentUser,
  onToast,
  onOpenCopilot,
  onPlanWithCopilot,
  onDataChanged,
}: JoinerViewProps) {
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pillar, setPillar] = useState<"all" | Pillar>("all");
  const [updatingTaskId, setUpdatingTaskId] = useState<number | null>(null);
  const [taskError, setTaskError] = useState<string | null>(null);

  // Survey state
  const [surveyType, setSurveyType] = useState<SurveyType>("day_30");
  const [surveyScore, setSurveyScore] = useState<number>(4);
  const [surveyComment, setSurveyComment] = useState("");
  const [submittingSurvey, setSubmittingSurvey] = useState(false);

  // DSAR modal state
  const [dsarOpen, setDsarOpen] = useState(false);
  const [dsarData, setDsarData] = useState<DSARExport | null>(null);
  const [dsarLoading, setDsarLoading] = useState(false);
  const [showAllActivity, setShowAllActivity] = useState(false);

  // POSH Proof Quiz state
  const [poshQuiz, setPoshQuiz] = useState<ActivePoshQuizResponse | null>(null);
  const [quizOpen, setQuizOpen] = useState(false);
  const [quizAnswers, setQuizAnswers] = useState<Record<string, string | number>>({});
  const [quizSubmitting, setQuizSubmitting] = useState(false);
  const [quizResult, setQuizResult] = useState<QuizSubmitResult | null>(null);
  const [quizError, setQuizError] = useState<string | null>(null);

  const loadDashboard = async () => {
    setLoading(true);
    setError(null);
    try {
      const [data, activeQuiz] = await Promise.all([
        api.getDashboard(currentUser.id, currentUser.id),
        api.getActivePoshQuiz(currentUser.id).catch(() => null),
      ]);
      setDashboard(data);
      setPoshQuiz(activeQuiz);
    } catch (err) {
      const msg = err instanceof ApiError ? `${err.status ? `${err.status}: ` : ""}${err.message}` : "Failed to load dashboard";
      setError(msg);
    } finally {
      setLoading(false);
    }
  };

  const openPoshQuizModal = () => {
    setQuizAnswers({});
    setQuizResult(null);
    setQuizError(null);
    setQuizOpen(true);
  };

  const handleSubmitPoshQuiz = async () => {
    if (!poshQuiz?.quiz) return;
    setQuizSubmitting(true);
    setQuizError(null);
    try {
      const res = await api.submitPoshQuiz(poshQuiz.quiz.id, quizAnswers, currentUser.id);
      setQuizResult(res);
      await loadDashboard();
      onDataChanged();
      if (res.passed) {
        onToast("success", `POSH Quiz passed (${res.score}/${res.total}) — Sensitive access unlocked`);
      } else {
        onToast("warning", `Score ${res.score}/${res.total} — Review feedback and retry`);
      }
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Failed to submit quiz";
      setQuizError(msg);
    } finally {
      setQuizSubmitting(false);
    }
  };

  useEffect(() => {
    setPillar("all");
    setShowAllActivity(false);
    void loadDashboard();
  }, [currentUser.id]);

  const tasksByPhase = useMemo(() => {
    const groups: Record<Phase, TaskItem[]> = {
      pre_joining: [],
      onboarding: [],
      post_onboarding: [],
    };
    if (!dashboard) return groups;
    for (const t of dashboard.tasks) {
      if (pillar !== "all" && t.pillar !== pillar) continue;
      groups[t.phase].push(t);
    }
    return groups;
  }, [dashboard, pillar]);

  const taskTitleByKey = useMemo(() => {
    const map = new Map<string, string>();
    if (!dashboard) return map;
    for (const t of dashboard.tasks) {
      map.set(t.task_key, t.title);
    }
    return map;
  }, [dashboard]);

  const companyBlockers = useMemo(() => {
    if (!dashboard) return [];
    return dashboard.metrics.critical_path_blockers.filter(
      (b) => b.owner_type !== "joiner" && (b.blocked_days > 0 || b.status === "in_progress")
    );
  }, [dashboard]);

  const focusItems = useMemo(() => {
    if (!dashboard) return [];
    return getTodaysFocusTasks(dashboard.tasks, "joiner", 3);
  }, [dashboard]);

  const handleStatusChange = async (task: TaskItem, nextStatus: TaskStatus) => {
    if (task.status === nextStatus) return;
    setUpdatingTaskId(task.id);
    setTaskError(null);
    try {
      const updated = await api.patchTask(task.id, { status: nextStatus }, currentUser.id);
      setDashboard(updated);
      onDataChanged();
      onToast("success", `Updated "${task.title}" to ${nextStatus.replace("_", " ")}`);
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Failed to update task";
      setTaskError(msg);
      onToast("danger", msg);
    } finally {
      setUpdatingTaskId(null);
    }
  };

  const handleSurveySubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmittingSurvey(true);
    try {
      await api.submitSurvey(
        {
          survey_type: surveyType,
          score: surveyScore,
          comment: surveyComment.trim() || undefined,
        },
        currentUser.id
      );
      setSurveyComment("");
      onToast("success", `${surveyType === "day_30" ? "Day-30" : "Day-90"} survey submitted`);
      await loadDashboard();
    } catch (err) {
      const msg = err instanceof ApiError ? `${err.status}: ${err.message}` : "Failed to submit survey";
      onToast("danger", msg);
    } finally {
      setSubmittingSurvey(false);
    }
  };

  const openDsar = async () => {
    setDsarOpen(true);
    setDsarLoading(true);
    try {
      const data = await api.exportMyData(currentUser.id, currentUser.id);
      setDsarData(data);
    } catch (err) {
      const msg = err instanceof ApiError ? `${err.status}: ${err.message}` : "Export failed";
      onToast("danger", msg);
      setDsarOpen(false);
    } finally {
      setDsarLoading(false);
    }
  };

  const downloadDsar = () => {
    if (!dsarData) return;
    const blob = new Blob([JSON.stringify(dsarData, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `rampway-my-data-${currentUser.id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (loading) {
    return (
      <div className="space-y-6">
        <div className="rw-card h-28 animate-pulse bg-[#F5F5F4]" />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="rw-card h-24 animate-pulse bg-[#F5F5F4]" />
          ))}
        </div>
      </div>
    );
  }

  if (error || !dashboard) {
    return (
      <div className="rw-card border-[#FECACA] bg-[#FEF2F2] text-[#991B1B]">
        <div className="flex items-center gap-2 font-medium">
          <AlertTriangle className="h-4 w-4" />
          <span>{error || "Unable to load onboarding dashboard."}</span>
        </div>
      </div>
    );
  }

  const { employee, manager, metrics, welcome_line } = dashboard;
  const isLocked = metrics.sensitive_access_status === "LOCKED";

  return (
    <div className="space-y-6">
      {/* Header */}
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rw-badge rw-badge-accent">{employee.entity}</span>
            <span className="rw-badge">{employee.department}</span>
            <span className="text-[12px] text-[#78716C] rw-tabular">
              Joined {employee.join_date}
            </span>
          </div>
          <h1 className="text-[24px] font-semibold tracking-[-0.02em] text-[#1C1917]">
            Welcome aboard, {employee.name}
          </h1>
          <p className="text-[13.5px] text-[#57534E]">
            {employee.designation} · {welcome_line}
            {manager ? ` · Manager: ${manager.name}` : ""}
            {employee.buddy_name ? ` · Buddy: ${employee.buddy_name}` : ""}
          </p>
        </div>

        <button type="button" onClick={openDsar} className="rw-btn-ghost self-start sm:self-auto">
          <FileJson className="h-3.5 w-3.5 text-[#57534E]" />
          <span>My Data (DSAR)</span>
        </button>
      </section>

      {/* 4-KPI Hairline Strip */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rw-card">
          <div className="text-[12px] font-medium text-[#78716C]">Joiner Output</div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-[28px] font-semibold tracking-[-0.02em] text-[#1C1917] rw-tabular">
              {metrics.joiner_output_pct}%
            </span>
            <span className="text-[12px] text-[#78716C]">your tasks</span>
          </div>
          <div className="mt-3 h-1.5 w-full rounded-full bg-[#F5F5F4] overflow-hidden">
            <div
              className="h-full rounded-full bg-[#1C1917]"
              style={{ width: `${Math.min(100, metrics.joiner_output_pct)}%` }}
            />
          </div>
        </div>

        <div className="rw-card">
          <div className="text-[12px] font-medium text-[#78716C]">Company Delivery</div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-[28px] font-semibold tracking-[-0.02em] text-[#1C1917] rw-tabular">
              {metrics.company_delivery_pct}%
            </span>
            <span className="text-[12px] text-[#78716C]">mgr / HR / IT</span>
          </div>
          <div className="mt-3 h-1.5 w-full rounded-full bg-[#F5F5F4] overflow-hidden">
            <div
              className="h-full rounded-full bg-[#57534E]"
              style={{ width: `${Math.min(100, metrics.company_delivery_pct)}%` }}
            />
          </div>
        </div>

        <div className="rw-card">
          <div className="text-[12px] font-medium text-[#78716C]">Time-to-First-Win</div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-[28px] font-semibold tracking-[-0.02em] text-[#1C1917] rw-tabular">
              {metrics.days_to_first_win !== null ? `${metrics.days_to_first_win}d` : "—"}
            </span>
            <span className={metrics.first_win_completed ? "rw-badge rw-badge-success" : "rw-badge rw-badge-warning"}>
              {metrics.first_win_completed ? "Achieved" : "In progress"}
            </span>
          </div>
          <p className="mt-2 text-[12px] text-[#78716C] rw-tabular">
            Overall: {metrics.completed_tasks}/{metrics.total_tasks} ({metrics.overall_progress_pct}%)
          </p>
        </div>

        <div className="rw-card">
          <div className="text-[12px] font-medium text-[#78716C]">Sensitive Access</div>
          <div className="mt-2">
            <span className={isLocked ? "rw-badge rw-badge-danger" : "rw-badge rw-badge-success"}>
              {isLocked ? (
                <>
                  <Lock className="h-3 w-3" />
                  LOCKED — POSH Pending
                </>
              ) : (
                <>
                  <Unlock className="h-3 w-3" />
                  UNLOCKED
                </>
              )}
            </span>
          </div>
          <p className="mt-2.5 text-[12px] text-[#78716C]">
            {isLocked
              ? "Complete Week-1 POSH & PII Training to unlock live systems."
              : "Compliance verified. Production access eligible."}
          </p>
        </div>
      </section>

      {/* Company-Side Blocker Callout */}
      {companyBlockers.length > 0 && (
        <section className="rounded-xl border border-[#FDE68A] bg-[#FFFBEB] px-5 py-4">
          <div className="flex items-start gap-3">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[#92400E]" />
            <div className="space-y-1">
              <div className="text-[13px] font-semibold text-[#92400E]">
                Waiting on company-owned action
              </div>
              <p className="text-[13px] text-[#92400E]">
                {companyBlockers[0].title} (owned by{" "}
                <span className="font-medium">
                  {formatLabel(companyBlockers[0].owner_type)}
                </span>
                {companyBlockers[0].blocked_days > 0
                  ? `, overdue ${companyBlockers[0].blocked_days}d`
                  : ""}
                ) is blocking:{" "}
                <span className="font-medium">
                  {companyBlockers[0].blocked_task_keys
                    .map((key) => taskTitleByKey.get(key) ?? key)
                    .join(", ")}
                </span>
                . This delay is tracked on the company delivery side, not your output score.
              </p>
            </div>
          </div>
        </section>
      )}

      {/* Multi-Entity Context Bridge */}
      <section className="rw-card-compact flex flex-wrap items-center justify-between gap-3">
        <div className="text-[12px] font-medium text-[#78716C]">
          AceVector Ecosystem Context
        </div>
        <div className="flex flex-wrap items-center gap-2 text-[12px]">
          {ENTITIES.map((label, idx) => {
            const active = isEntityActive(label, employee.entity);
            return (
              <div key={label} className="flex items-center gap-2">
                <span
                  className={
                    active
                      ? "rounded-full border border-[#FED7AA] bg-[#FFF7ED] px-2.5 py-0.5 font-medium text-[#C2410C]"
                      : "rounded-full border border-[#E7E5E4] bg-[#FAFAF9] px-2.5 py-0.5 text-[#57534E]"
                  }
                >
                  {label}
                </span>
                {idx < ENTITIES.length - 1 && (
                  <ArrowRight className="h-3.5 w-3.5 text-[#A8A29E]" />
                )}
              </div>
            );
          })}
        </div>
      </section>

      {/* Main Grid: Task Journey + Survey */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          {/* Pillar filter bar */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-[16px] font-semibold tracking-[-0.01em] text-[#1C1917]">
              90-Day LaUnChpad Journey
            </h2>
            <div className="flex flex-wrap items-center gap-1.5">
              {PILLARS.map((p) => (
                <button
                  key={p.key}
                  type="button"
                  onClick={() => setPillar(p.key)}
                  className={
                    pillar === p.key
                      ? "rounded-full border border-[#1C1917] bg-[#1C1917] px-3 py-1 text-[12px] font-medium text-white"
                      : "rounded-full border border-[#E7E5E4] bg-[#FFFFFF] px-3 py-1 text-[12px] font-medium text-[#57534E] hover:border-[#D6D3D1]"
                  }
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>

          {taskError && (
            <div className="flex items-start justify-between gap-3 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-[12.5px] font-medium text-[#991B1B]">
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

          {PHASE_META.map((phase) => {
            const list = tasksByPhase[phase.key];
            if (list.length === 0) return null;
            const doneCount = list.filter((t) => t.status === "completed").length;
            return (
              <section key={phase.key} className="rw-card p-0 overflow-hidden">
                <div className="flex items-center justify-between border-b border-[#E7E5E4] bg-[#FAFAF9] px-6 py-4">
                  <div>
                    <h3 className="text-[14px] font-semibold text-[#1C1917]">{phase.label}</h3>
                    <p className="text-[12px] text-[#78716C]">{phase.sub}</p>
                  </div>
                  <span className="text-[12px] font-medium text-[#57534E] rw-tabular">
                    {doneCount}/{list.length} done
                  </span>
                </div>

                <ul className="divide-y divide-[#E7E5E4]">
                  {list.map((task) => (
                    <li
                      key={task.id}
                      className="flex flex-col gap-3 px-6 py-4 sm:flex-row sm:items-start sm:justify-between"
                    >
                      <div className="min-w-0 space-y-1.5">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-[13.5px] font-medium text-[#1C1917]">
                            {task.title}
                          </span>
                          {task.is_compliance && (
                            <span className="rw-badge rw-badge-danger">Compliance</span>
                          )}
                          {task.is_first_win && (
                            <span className="rw-badge rw-badge-accent">First Win</span>
                          )}
                          {task.overdue_days > 0 && task.status !== "completed" && (
                            <span className="rw-badge rw-badge-danger rw-tabular">
                              <Clock className="h-3 w-3" />
                              Overdue {task.overdue_days}d
                            </span>
                          )}
                        </div>
                        <p className="text-[12.5px] text-[#57534E]">{task.description}</p>
                        <div className="flex flex-wrap items-center gap-2 text-[11.5px] text-[#78716C]">
                          <span className="rw-badge">
                            {formatLabel(task.owner_type)}
                          </span>
                          <span className="rw-badge capitalize">{task.pillar}</span>
                          <span className="rw-tabular">{task.timeline_label}</span>
                          {task.depends_on_key && (
                            <span className="text-[#78716C]">
                              {task.is_blocked ? "Blocked by" : "After"}:{" "}
                              <span>
                                {taskTitleByKey.get(task.depends_on_key) ?? task.depends_on_key}
                              </span>
                            </span>
                          )}
                        </div>
                        {task.feedback_note && (
                          <p className="mt-1 text-[12px] text-[#57534E] italic">
                            Note: {task.feedback_note}
                          </p>
                        )}
                      </div>

                      <div className="flex shrink-0 flex-col items-end gap-1">
                        {task.is_compliance || task.task_key === "posh_pii_training" ? (
                          task.status === "completed" ? (
                            <span className="rw-badge rw-badge-success">
                              <CheckCircle2 className="h-3 w-3" />
                              Completed · Verified
                            </span>
                          ) : poshQuiz?.quiz ? (
                            <div className="flex flex-col items-end gap-1">
                              <button
                                type="button"
                                onClick={openPoshQuizModal}
                                className="rw-btn-primary py-1.5 text-[12px]"
                              >
                                Take POSH Quiz
                              </button>
                              {poshQuiz.failed_count > 0 && (
                                <span className="rw-badge rw-badge-warning rw-tabular">
                                  Attempt {poshQuiz.attempt_count} failed · Retry
                                </span>
                              )}
                            </div>
                          ) : (
                            <span className="rw-badge">Quiz pending HR approval</span>
                          )
                        ) : (
                          <div className="flex items-center gap-2">
                            <span className={STATUS_BADGE[task.status]}>
                              {task.status === "completed" && <CheckCircle2 className="h-3 w-3" />}
                              {task.status.replace("_", " ")}
                            </span>
                            {task.owner_type === "joiner" && (
                              <select
                                aria-label={`Status for ${task.title}`}
                                value={task.status}
                                disabled={updatingTaskId === task.id}
                                onChange={(e) => handleStatusChange(task, e.target.value as TaskStatus)}
                                className="rw-input py-1.5 text-[12px]"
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
                            )}
                          </div>
                        )}
                        {task.owner_type === "joiner" &&
                          !task.is_compliance &&
                          task.task_key !== "posh_pii_training" &&
                          task.is_blocked &&
                          task.status !== "completed" &&
                          task.depends_on_key && (
                            <span className="max-w-[240px] text-right text-[11px] text-[#92400E]">
                              Blocked until {taskTitleByKey.get(task.depends_on_key) ?? task.depends_on_key} is done
                            </span>
                          )}
                      </div>
                    </li>
                  ))}
                </ul>
              </section>
            );
          })}
        </div>

        {/* Right Sidebar: Today's Focus + Survey + Recent Activity */}
        <aside className="space-y-6">
          <TodaysFocusCard
            items={focusItems}
            subtitle="Top unblocked tasks you own"
            onOpenCopilot={onOpenCopilot}
            onPlanWithCopilot={() => onPlanWithCopilot(buildJoinerPlanPrompt(focusItems))}
          />

          <section className="rw-card space-y-4">
            <div>
              <h3 className="text-[14px] font-semibold text-[#1C1917]">Experience Survey</h3>
              <p className="text-[12px] text-[#78716C]">
                Share candid feedback for Day 30 or Day 90 check-ins.
              </p>
            </div>
            <form onSubmit={handleSurveySubmit} className="space-y-3">
              <div className="grid grid-cols-2 gap-2">
                <select
                  value={surveyType}
                  onChange={(e) => setSurveyType(e.target.value as SurveyType)}
                  className="rw-input text-[12.5px]"
                >
                  <option value="day_30">Day 30</option>
                  <option value="day_90">Day 90</option>
                </select>
                <select
                  value={surveyScore}
                  onChange={(e) => setSurveyScore(Number(e.target.value))}
                  className="rw-input text-[12.5px] rw-tabular"
                >
                  {[5, 4, 3, 2, 1].map((s) => (
                    <option key={s} value={s}>
                      Score: {s}/5
                    </option>
                  ))}
                </select>
              </div>
              <textarea
                rows={3}
                value={surveyComment}
                onChange={(e) => setSurveyComment(e.target.value)}
                placeholder="What went well or what is slowing you down?"
                className="rw-input w-full resize-none"
              />
              <button
                type="submit"
                disabled={submittingSurvey}
                className="rw-btn-primary w-full"
              >
                {submittingSurvey ? "Submitting..." : "Submit Survey"}
              </button>
            </form>

            {dashboard.surveys.length > 0 && (
              <div className="border-t border-[#E7E5E4] pt-3 space-y-2">
                <div className="text-[11.5px] font-medium text-[#78716C]">Submitted</div>
                {dashboard.surveys.map((s) => (
                  <div
                    key={s.id}
                    className="rounded-lg border border-[#E7E5E4] bg-[#FAFAF9] px-3 py-2 text-[12px]"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-medium text-[#1C1917]">
                        {s.survey_type === "day_30" ? "Day-30" : "Day-90"}
                      </span>
                      <span
                        className={
                          (s.score ?? 0) <= 2
                            ? "rw-badge rw-badge-danger rw-tabular"
                            : s.score === 3
                              ? "rw-badge rw-badge-warning rw-tabular"
                              : "rw-badge rw-badge-success rw-tabular"
                        }
                      >
                        {s.score}/5
                      </span>
                    </div>
                    {s.comment && <p className="mt-1 text-[#57534E]">{s.comment}</p>}
                  </div>
                ))}
              </div>
            )}
          </section>

          <section className="rw-card space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-[14px] font-semibold text-[#1C1917]">Recent Activity</h3>
              {dashboard.recent_events.length > 5 && (
                <button
                  type="button"
                  onClick={() => setShowAllActivity((v) => !v)}
                  className="text-[12px] font-medium text-[#57534E] hover:text-[#1C1917]"
                >
                  {showAllActivity ? "Show less" : `Show all (${dashboard.recent_events.length})`}
                </button>
              )}
            </div>
            {(() => {
              const parseUtc = (iso: string) => {
                const t = iso.trim();
                const hasTz = /(?:Z|[+-]\d{2}:\d{2})$/i.test(t);
                return new Date(hasTz ? t : `${t.replace(" ", "T")}Z`).getTime() || 0;
              };
              const sorted = [...dashboard.recent_events].sort(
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
                      <p className="text-[#1C1917]">{ev.title}</p>
                      <p className="text-[11px] text-[#78716C] rw-tabular">
                        {formatIST(ev.created_at)}
                      </p>
                    </li>
                  ))}
                </ul>
              );
            })()}
          </section>
        </aside>
      </div>

      {/* DSAR Modal */}
      {dsarOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#1C1917]/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="My Data DSAR Export"
        >
          <div className="flex max-h-[85vh] w-full max-w-2xl flex-col rounded-xl border border-[#E7E5E4] bg-[#FFFFFF]">
            <div className="flex items-center justify-between border-b border-[#E7E5E4] px-6 py-4">
              <div>
                <h2 className="text-[15px] font-semibold text-[#1C1917]">
                  My Data Export (Mini-DSAR)
                </h2>
                <p className="text-[12px] text-[#78716C]">
                  Read-only JSON copy of your own onboarding records.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setDsarOpen(false)}
                className="rw-btn-ghost p-1.5"
                aria-label="Close modal"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="flex-1 overflow-auto p-6">
              {dsarLoading ? (
                <p className="text-[13px] text-[#78716C]">Preparing export…</p>
              ) : (
                <pre className="rounded-lg border border-[#E7E5E4] bg-[#FAFAF9] p-4 font-mono text-[11.5px] leading-relaxed text-[#1C1917] overflow-x-auto">
                  {JSON.stringify(dsarData, null, 2)}
                </pre>
              )}
            </div>
            <div className="flex items-center justify-end gap-2 border-t border-[#E7E5E4] px-6 py-3">
              <button type="button" onClick={() => setDsarOpen(false)} className="rw-btn-ghost">
                Close
              </button>
              <button
                type="button"
                disabled={!dsarData}
                onClick={downloadDsar}
                className="rw-btn-primary"
              >
                <Download className="h-3.5 w-3.5" />
                Download JSON
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Centered 16:9-proportioned POSH & PII Proof Quiz Modal */}
      {quizOpen && poshQuiz?.quiz && (() => {
        const qs = poshQuiz.quiz.questions;
        const answeredCount = qs.filter((q) => {
          const v = quizAnswers[q.id];
          return v !== undefined && String(v).trim() !== "";
        }).length;
        return (
          <div
            className="fixed inset-0 z-50 flex items-center justify-center bg-[#1C1917]/35 p-4"
            role="dialog"
            aria-modal="true"
            aria-label="POSH & PII Compliance Proof Quiz"
          >
            <div className="flex max-h-[85vh] w-full max-w-3xl flex-col rounded-xl border border-[#E7E5E4] bg-[#FFFFFF]">
              <div className="flex items-center justify-between border-b border-[#E7E5E4] px-6 py-4">
                <div>
                  <h2 className="text-[15px] font-semibold text-[#1C1917]">
                    {poshQuiz.quiz.title}
                  </h2>
                  <p className="text-[12px] text-[#78716C] rw-tabular">
                    Score {poshQuiz.quiz.pass_threshold}/{qs.length} to unlock sensitive access ·{" "}
                    {answeredCount}/{qs.length} answered
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setQuizOpen(false)}
                  className="rw-btn-ghost p-1.5"
                  aria-label="Close quiz modal"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>

              <div className="flex-1 overflow-y-auto p-6 space-y-5">
                {quizError && (
                  <div className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-2.5 text-[12.5px] text-[#991B1B]">
                    {quizError}
                  </div>
                )}

                {quizResult ? (
                  <div className="space-y-4">
                    <div
                      className={
                        quizResult.passed
                          ? "rounded-xl border border-[#D9F99D] bg-[#F7FEE7] p-5 text-[#3F6212]"
                          : "rounded-xl border border-[#FECACA] bg-[#FEF2F2] p-5 text-[#991B1B]"
                      }
                    >
                      <div className="text-[16px] font-semibold rw-tabular">
                        {quizResult.passed ? "Quiz Passed" : "Not Passed Yet"} —{" "}
                        {quizResult.score}/{quizResult.total}
                      </div>
                      <p className="mt-1 text-[13px]">
                        {quizResult.passed
                          ? `POSH & PII Training is verified complete. Sensitive access is now ${quizResult.sensitive_access_status}.`
                          : `Attempt #${quizResult.attempt_number}. You need ${quizResult.pass_threshold}/${quizResult.total} to unlock sensitive access. Review explanations below and retry.`}
                      </p>
                    </div>

                    <div className="space-y-2.5">
                      {qs.map((q, idx) => {
                        const fb = quizResult.feedback.find((f) => f.id === q.id);
                        return (
                          <div
                            key={q.id}
                            className="rounded-lg border border-[#E7E5E4] bg-[#FAFAF9] p-3.5 text-[12.5px]"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-medium text-[#1C1917]">
                                Q{idx + 1}. {q.prompt}
                              </span>
                              <span
                                className={
                                  fb?.correct
                                    ? "rw-badge rw-badge-success shrink-0"
                                    : "rw-badge rw-badge-danger shrink-0"
                                }
                              >
                                {fb?.correct ? "Correct" : "Incorrect"}
                              </span>
                            </div>
                            {fb?.explanation && (
                              <p className="mt-1 text-[12px] text-[#57534E]">{fb.explanation}</p>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                ) : (
                  <div className="space-y-5">
                    {qs.map((q, idx) => (
                      <div key={q.id} className="space-y-2.5">
                        <div className="text-[13.5px] font-medium text-[#1C1917]">
                          {idx + 1}. {q.prompt}
                        </div>
                        {q.type === "mcq" ? (
                          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                            {(q.options ?? []).map((opt, oIdx) => {
                              const selected = quizAnswers[q.id] === oIdx;
                              return (
                                <label
                                  key={oIdx}
                                  className={
                                    selected
                                      ? "flex items-start gap-2.5 rounded-lg border border-[#1C1917] bg-[#FAFAF9] px-3.5 py-2.5 text-[12.5px] text-[#1C1917]"
                                      : "flex items-start gap-2.5 rounded-lg border border-[#E7E5E4] bg-[#FFFFFF] px-3.5 py-2.5 text-[12.5px] text-[#57534E] hover:border-[#D6D3D1]"
                                  }
                                >
                                  <input
                                    type="radio"
                                    name={`joiner-q-${q.id}`}
                                    className="mt-0.5"
                                    checked={selected}
                                    onChange={() =>
                                      setQuizAnswers((prev) => ({ ...prev, [q.id]: oIdx }))
                                    }
                                  />
                                  <span>{opt}</span>
                                </label>
                              );
                            })}
                          </div>
                        ) : (
                          <input
                            type="text"
                            value={String(quizAnswers[q.id] ?? "")}
                            onChange={(e) =>
                              setQuizAnswers((prev) => ({ ...prev, [q.id]: e.target.value }))
                            }
                            placeholder="Enter a short answer (e.g., 1–3 words)…"
                            className="rw-input w-full"
                          />
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="flex items-center justify-end gap-2 border-t border-[#E7E5E4] px-6 py-3">
                <button type="button" onClick={() => setQuizOpen(false)} className="rw-btn-ghost">
                  Close
                </button>
                {quizResult ? (
                  !quizResult.passed && (
                    <button
                      type="button"
                      onClick={() => {
                        setQuizAnswers({});
                        setQuizResult(null);
                      }}
                      className="rw-btn-primary"
                    >
                      Retry Quiz
                    </button>
                  )
                ) : (
                  <button
                    type="button"
                    disabled={quizSubmitting || answeredCount < qs.length}
                    onClick={handleSubmitPoshQuiz}
                    className="rw-btn-primary"
                  >
                    {quizSubmitting ? "Grading…" : "Submit Quiz"}
                  </button>
                )}
              </div>
            </div>
          </div>
        );
      })()}
    </div>
  );
}

