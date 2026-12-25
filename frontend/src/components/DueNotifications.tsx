import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Bell, Check, MessageSquare, X } from "lucide-react";
import { ApiError, api } from "../api";
import type { Dashboard, Employee, ToastMessage } from "../types";
import { formatLabel } from "../utils/format";
import {
  type DueItem,
  buildDueItems,
  buildHRPlanPrompt,
} from "../utils/priority";

interface DueNotificationsProps {
  currentUser: Employee | null;
  refreshTick: number;
  dismissedToastUsers: Set<string>;
  onDismissDueToast: (userId: string) => void;
  onOpenCopilot: () => void;
  onPlanWithCopilot: (promptText: string) => void;
  onOpenActionQueue: () => void;
  onDataChanged?: () => void;
  onToast?: (kind: ToastMessage["kind"], text: string) => void;
}

export function DueNotifications({
  currentUser,
  refreshTick,
  dismissedToastUsers,
  onDismissDueToast,
  onOpenCopilot,
  onPlanWithCopilot,
  onOpenActionQueue,
  onDataChanged,
  onToast,
}: DueNotificationsProps) {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<DueItem[]>([]);
  const [hasComplianceLock, setHasComplianceLock] = useState(false);
  const [pendingApprovals, setPendingApprovals] = useState(0);
  const [busyTaskId, setBusyTaskId] = useState<number | null>(null);
  const [popoverError, setPopoverError] = useState<string | null>(null);
  const containerRef = useRef<HTMLDivElement>(null);

  // Close popover on outside click / Escape
  useEffect(() => {
    if (!open) return;
    const onMouseDown = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onMouseDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onMouseDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  // Close popover when switching demo users
  useEffect(() => {
    setOpen(false);
    setPopoverError(null);
  }, [currentUser?.id]);

  const handleMarkDone = async (item: DueItem) => {
    if (!currentUser || !item.taskId) return;
    setBusyTaskId(item.taskId);
    setPopoverError(null);
    try {
      await api.patchTask(item.taskId, { status: "completed" }, currentUser.id);
      onToast?.("success", `Marked "${item.title}" completed`);
      onDataChanged?.();
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Failed to complete task";
      setPopoverError(msg);
      onToast?.("danger", msg);
    } finally {
      setBusyTaskId(null);
    }
  };

  // Fetch strictly read-only deterministic data (zero LLM/AI calls)
  useEffect(() => {
    if (!currentUser) {
      setItems([]);
      setPendingApprovals(0);
      setHasComplianceLock(false);
      return;
    }

    let cancelled = false;

    (async () => {
      try {
        let dashboards: Dashboard[] = [];
        let approvals = 0;

        if (currentUser.role_type === "joiner") {
          const d = await api.getDashboard(currentUser.id, currentUser.id);
          dashboards = [d];
        } else if (currentUser.role_type === "manager") {
          const reports = await api.getEmployees(currentUser.id);
          dashboards = await Promise.all(
            reports.map((r) => api.getDashboard(r.employee.id, currentUser.id))
          );
        } else if (currentUser.role_type === "hr") {
          const [queue, joiners] = await Promise.all([
            api.getActionQueue(currentUser.id),
            api.getEmployees(currentUser.id),
          ]);
          approvals = queue.filter((q) => q.status === "pending_approval").length;
          dashboards = await Promise.all(
            joiners.map((j) => api.getDashboard(j.employee.id, currentUser.id))
          );
        }

        if (cancelled) return;
        const result = buildDueItems({
          role: currentUser.role_type,
          dashboards,
          pendingApprovalCount: approvals,
        });
        setItems(result.items);
        setHasComplianceLock(result.hasComplianceLock);
        setPendingApprovals(approvals);
      } catch {
        if (cancelled) return;
        setItems([]);
        setHasComplianceLock(false);
        setPendingApprovals(0);
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [currentUser?.id, currentUser?.role_type, refreshTick]);

  if (!currentUser) return null;

  const taskOnlyCount = items.filter((i) => i.kind === "task").length;
  // For HR, count exact pending_approval Action Queue rows + overdue self-owned HR tasks
  const count =
    currentUser.role_type === "hr" ? pendingApprovals + taskOnlyCount : items.length;

  const summaryText = (() => {
    if (currentUser.role_type === "joiner" && hasComplianceLock) {
      return `POSH Compliance Lock active — ${taskOnlyCount} ${taskOnlyCount === 1 ? "action" : "actions"} pending`;
    }
    if (currentUser.role_type === "hr" && pendingApprovals > 0 && taskOnlyCount > 0) {
      return `${pendingApprovals} pending ${pendingApprovals === 1 ? "approval" : "approvals"} · ${taskOnlyCount} overdue ${formatLabel("hr")} ${taskOnlyCount === 1 ? "task" : "tasks"}`;
    }
    if (currentUser.role_type === "hr" && pendingApprovals > 0) {
      return `${pendingApprovals} pending Action Queue ${pendingApprovals === 1 ? "approval" : "approvals"} require review`;
    }
    return `${taskOnlyCount} overdue ${taskOnlyCount === 1 ? "task requires" : "tasks require"} your action`;
  })();

  const handleDismissToast = () => {
    onDismissDueToast(currentUser.id);
  };

  const handleViewFromToast = () => {
    onDismissDueToast(currentUser.id);
    if (currentUser.role_type === "hr" && pendingApprovals > 0) {
      onOpenActionQueue();
    } else {
      setOpen(true);
    }
  };

  const showToast = count > 0 && !open && !dismissedToastUsers.has(currentUser.id);

  return (
    <>
      <div className="relative" ref={containerRef}>
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          aria-label={`Due notifications (${count})`}
          aria-expanded={open}
          className="rw-btn-ghost relative px-2.5"
        >
          <Bell className="h-3.5 w-3.5 text-[#57534E]" />
          {count > 0 && (
            <span className="inline-flex min-w-[18px] items-center justify-center rounded-full bg-[#C2410C] px-1 text-[10.5px] font-semibold leading-[18px] text-white rw-tabular">
              {count}
            </span>
          )}
        </button>

        {open && (
          <div
            role="dialog"
            aria-label="Your action items"
            className="absolute right-0 top-full z-40 mt-2 w-[360px] max-w-[calc(100vw-2rem)] rounded-xl border border-[#E7E5E4] bg-[#FFFFFF]"
          >
            <div className="flex items-center justify-between border-b border-[#E7E5E4] px-4 py-3">
              <div>
                <h3 className="text-[13.5px] font-semibold text-[#1C1917]">
                  Your Action Items
                </h3>
                <p className="text-[11.5px] text-[#78716C]">
                  {formatLabel(currentUser.role_type)} scope · {currentUser.name}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setOpen(false)}
                aria-label="Close notifications"
                className="rounded-md p-1 text-[#78716C] hover:bg-[#F5F5F4] hover:text-[#1C1917]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>

            <div className="max-h-72 overflow-y-auto px-4 py-2">
              {popoverError && (
                <div className="mb-2 flex items-start justify-between gap-2 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-[11.5px] font-medium text-[#991B1B]">
                  <span>{popoverError}</span>
                  <button
                    type="button"
                    onClick={() => setPopoverError(null)}
                    aria-label="Dismiss error"
                    className="shrink-0 text-[#991B1B]"
                  >
                    <X className="h-3 w-3" />
                  </button>
                </div>
              )}
              {items.length === 0 ? (
                <p className="py-5 text-center text-[12.5px] text-[#78716C]">
                  All caught up on your action items.
                </p>
              ) : (
                <ul className="divide-y divide-[#E7E5E4]">
                  {items.map((item) => (
                    <li key={item.id} className="py-2.5 space-y-1">
                      <div className="flex items-start justify-between gap-2">
                        <span className="text-[12.5px] font-medium leading-snug text-[#1C1917]">
                          {item.title}
                        </span>
                        <span
                          className={
                            item.kind === "approval"
                              ? "rw-badge rw-badge-accent shrink-0"
                              : "rw-badge rw-badge-danger shrink-0"
                          }
                        >
                          {item.badge}
                        </span>
                      </div>
                      <div className="flex items-center justify-between gap-2">
                        <p className="text-[11.5px] text-[#78716C] rw-tabular">{item.subtitle}</p>
                        {(currentUser.role_type === "hr" || currentUser.role_type === "manager") &&
                          item.kind === "task" &&
                          item.taskId !== undefined &&
                          item.badge !== "Compliance Lock" && (
                            <button
                              type="button"
                              disabled={busyTaskId === item.taskId}
                              onClick={() => handleMarkDone(item)}
                              className="inline-flex shrink-0 items-center gap-1 rounded-md border border-[#E7E5E4] bg-[#FFFFFF] px-2 py-0.5 text-[11px] font-medium text-[#1C1917] hover:bg-[#FAFAF9]"
                            >
                              <Check className="h-3 w-3" />
                              {busyTaskId === item.taskId ? "Saving…" : "Mark Done"}
                            </button>
                          )}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="space-y-2 border-t border-[#E7E5E4] bg-[#FAFAF9] px-4 py-3 rounded-b-xl">
              {currentUser.role_type === "hr" && pendingApprovals > 0 && (
                <button
                  type="button"
                  onClick={() => {
                    setOpen(false);
                    onOpenActionQueue();
                  }}
                  className="rw-btn-primary w-full"
                >
                  Open Action Queue
                </button>
              )}
              <button
                type="button"
                onClick={() => {
                  setOpen(false);
                  if (items.length === 0) {
                    onOpenCopilot();
                    return;
                  }
                  if (currentUser.role_type === "hr") {
                    onPlanWithCopilot(buildHRPlanPrompt(items, pendingApprovals));
                  } else if (currentUser.role_type === "manager") {
                    const summary = items
                      .map((i) => `${i.title} (${i.employeeName ?? "direct report"}, ${i.overdueDays ? `overdue ${i.overdueDays}d` : "due"})`)
                      .join(", ");
                    onPlanWithCopilot(
                      `Help me clear these pending manager tasks across my direct reports: ${summary}. Suggest a quick execution plan.`
                    );
                  } else {
                    const summary = items
                      .map((i) => `${i.title} (${i.overdueDays ? `overdue ${i.overdueDays}d` : i.badge})`)
                      .join(", ");
                    onPlanWithCopilot(
                      `Help me prioritize and knock out my top tasks today: ${summary}. Give me a short step-by-step plan using the policy docs.`
                    );
                  }
                }}
                className="inline-flex items-center gap-1.5 text-[12px] font-medium text-[#57534E] hover:text-[#1C1917]"
              >
                <MessageSquare className="h-3 w-3" />
                <span>{items.length > 0 ? "Plan with Copilot" : "Ask Copilot"}</span>
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Subtle dismissible top-right banner toast (hidden whenever Bell popover is open or dismissed in memory) */}
      {showToast && (
        <div
          role="status"
          className="fixed right-6 top-[74px] z-40 flex max-w-md items-center gap-3 rounded-xl border border-[#FDE68A] bg-[#FFFBEB] px-4 py-2.5 text-[12.5px] text-[#92400E]"
        >
          <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-[#92400E]" />
          <span className="min-w-0 flex-1 font-medium leading-snug rw-tabular">
            {summaryText}
          </span>
          <button
            type="button"
            onClick={handleViewFromToast}
            className="shrink-0 rounded-md border border-[#FDE68A] bg-[#FFFFFF] px-2.5 py-1 text-[11.5px] font-semibold text-[#1C1917] hover:bg-[#FAFAF9]"
          >
            View
          </button>
          <button
            type="button"
            onClick={handleDismissToast}
            aria-label="Dismiss reminder"
            className="shrink-0 text-[#92400E]/80 hover:text-[#92400E]"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}
    </>
  );
}

