import type { Dashboard, RoleType, TaskItem } from "../types";

export type FocusReason = "Compliance Lock" | "Overdue" | "First Win" | "Due Soon";

export interface FocusTaskItem {
  task: TaskItem;
  employeeId?: string;
  employeeName?: string;
  reason: FocusReason;
}

export interface DueItem {
  id: string;
  taskId?: number;
  title: string;
  subtitle: string;
  badge: "Compliance Lock" | "Overdue" | "Pending Approval";
  kind: "task" | "approval";
  employeeId?: string;
  employeeName?: string;
  overdueDays?: number;
}

export function isTaskUnblocked(task: TaskItem, employeeTasks: TaskItem[]): boolean {
  if (task.is_blocked) return false;
  if (!task.depends_on_key) return true;
  const dep = employeeTasks.find((t) => t.task_key === task.depends_on_key);
  if (!dep) return true;
  return dep.status === "completed";
}

function classifyReason(task: TaskItem): FocusReason {
  if (task.is_compliance && task.status !== "completed") return "Compliance Lock";
  if (task.overdue_days > 0) return "Overdue";
  if (task.is_first_win) return "First Win";
  return "Due Soon";
}

function compareFocusTasks(a: FocusTaskItem, b: FocusTaskItem): number {
  const ta = a.task;
  const tb = b.task;

  // 1. Compliance lock tasks first
  const compA = ta.is_compliance ? 0 : 1;
  const compB = tb.is_compliance ? 0 : 1;
  if (compA !== compB) return compA - compB;

  // 2. Most overdue tasks next (highest overdue_days / oldest due_date first)
  const overA = ta.overdue_days > 0 ? 0 : 1;
  const overB = tb.overdue_days > 0 ? 0 : 1;
  if (overA !== overB) return overA - overB;
  if (ta.overdue_days > 0 && tb.overdue_days > 0 && ta.overdue_days !== tb.overdue_days) {
    return tb.overdue_days - ta.overdue_days;
  }

  // 3. Soonest due_date ascending (prefer First Real Win if tied)
  const dateCmp = ta.due_date.localeCompare(tb.due_date);
  if (dateCmp !== 0) return dateCmp;

  const fwA = ta.is_first_win ? 0 : 1;
  const fwB = tb.is_first_win ? 0 : 1;
  if (fwA !== fwB) return fwA - fwB;

  return ta.title.localeCompare(tb.title);
}

/**
 * Deterministically return top 2–3 self-owned, incomplete, unblocked tasks for a single employee.
 */
export function getTodaysFocusTasks(
  tasks: TaskItem[],
  ownerRole: RoleType,
  limit = 3,
  employeeMeta?: { id: string; name: string }
): FocusTaskItem[] {
  const roleKey = ownerRole.toLowerCase();
  const candidates: FocusTaskItem[] = tasks
    .filter(
      (t) =>
        t.owner_type.toLowerCase() === roleKey &&
        t.status !== "completed" &&
        isTaskUnblocked(t, tasks)
    )
    .map((task) => ({
      task,
      employeeId: employeeMeta?.id,
      employeeName: employeeMeta?.name,
      reason: classifyReason(task),
    }));

  candidates.sort(compareFocusTasks);
  return candidates.slice(0, limit);
}

/**
 * Deterministically rank top 2–3 self-owned, incomplete, unblocked tasks across multiple dashboards.
 */
export function getMultiEmployeeFocusTasks(
  dashboards: Dashboard[],
  ownerRole: RoleType,
  limit = 3
): FocusTaskItem[] {
  const roleKey = ownerRole.toLowerCase();
  const candidates: FocusTaskItem[] = [];
  for (const d of dashboards) {
    for (const task of d.tasks) {
      if (
        task.owner_type.toLowerCase() === roleKey &&
        task.status !== "completed" &&
        isTaskUnblocked(task, d.tasks)
      ) {
        candidates.push({
          task,
          employeeId: d.employee.id,
          employeeName: d.employee.name,
          reason: classifyReason(task),
        });
      }
    }
  }
  candidates.sort(compareFocusTasks);
  return candidates.slice(0, limit);
}

/**
 * Build strictly self-owned due notifications for the logged-in demo user.
 */
export function buildDueItems(params: {
  role: RoleType;
  dashboards: Dashboard[];
  pendingApprovalCount?: number;
}): { items: DueItem[]; hasComplianceLock: boolean } {
  const { role, dashboards, pendingApprovalCount = 0 } = params;
  const roleKey = role.toLowerCase();
  const items: DueItem[] = [];
  let hasComplianceLock = false;

  if (roleKey === "hr" && pendingApprovalCount > 0) {
    items.push({
      id: "hr-action-queue",
      title: `${pendingApprovalCount} pending ${pendingApprovalCount === 1 ? "approval" : "approvals"} in Action Queue`,
      subtitle: "Review and approve agent-drafted emails before send.",
      badge: "Pending Approval",
      kind: "approval",
    });
  }

  for (const d of dashboards) {
    for (const t of d.tasks) {
      if (t.owner_type.toLowerCase() !== roleKey || t.status === "completed") {
        continue;
      }
      const isCompPending = roleKey === "joiner" && t.is_compliance;
      const isOverdue = t.overdue_days > 0;
      if (!isOverdue && !isCompPending) {
        continue;
      }
      if (isCompPending) {
        hasComplianceLock = true;
      }
      const dueDetail = isOverdue
        ? `Overdue ${t.overdue_days}d · due ${t.due_date}`
        : `Due ${t.due_date}`;
      items.push({
        id: `task-${t.id}`,
        taskId: t.id,
        title: t.title,
        subtitle: roleKey === "joiner" ? dueDetail : `${d.employee.name} · ${dueDetail}`,
        badge: isCompPending ? "Compliance Lock" : "Overdue",
        kind: "task",
        employeeId: d.employee.id,
        employeeName: d.employee.name,
        overdueDays: t.overdue_days,
      });
    }
  }

  // Sort: Pending approval (HR) -> Compliance Lock -> most overdue
  items.sort((a, b) => {
    const rank = (x: DueItem) =>
      x.kind === "approval" ? 0 : x.badge === "Compliance Lock" ? 1 : 2;
    const ra = rank(a);
    const rb = rank(b);
    if (ra !== rb) return ra - rb;
    return (b.overdueDays ?? 0) - (a.overdueDays ?? 0);
  });

  return { items, hasComplianceLock };
}

function formatTaskDueStatus(task: TaskItem): string {
  if (task.overdue_days > 0) return `overdue ${task.overdue_days}d`;
  return `due ${task.due_date}`;
}

/**
 * Build a strictly self-scoped auto-prompt for a Joiner's Today's Focus items.
 */
export function buildJoinerPlanPrompt(items: FocusTaskItem[]): string {
  const list = items
    .map((i) => `${i.task.title} (${formatTaskDueStatus(i.task)})`)
    .join(", ");
  return `Help me prioritize and knock out my top tasks today: ${list}. Give me a short step-by-step plan using the policy docs.`;
}

/**
 * Build a strictly manager-scoped auto-prompt for direct-report manager tasks.
 */
export function buildManagerPlanPrompt(items: FocusTaskItem[]): string {
  const list = items
    .map((i) => `${i.task.title} (${i.employeeName ?? "direct report"}, ${formatTaskDueStatus(i.task)})`)
    .join(", ");
  return `Help me clear these pending manager tasks across my direct reports: ${list}. Suggest a quick execution plan.`;
}

/**
 * Build a strictly HR-scoped auto-prompt from Bell due items (pending approvals + overdue HR tasks).
 */
export function buildHRPlanPrompt(items: DueItem[], pendingApprovals: number): string {
  const parts: string[] = [];
  if (pendingApprovals > 0) {
    parts.push(
      `${pendingApprovals} pending Action Queue ${pendingApprovals === 1 ? "approval" : "approvals"}`
    );
  }
  const hrTasks = items.filter((i) => i.kind === "task");
  if (hrTasks.length > 0) {
    const taskList = hrTasks
      .map((t) => `${t.title} (${t.employeeName ?? "joiner"}, ${t.overdueDays ? `overdue ${t.overdueDays}d` : "due"})`)
      .join(", ");
    parts.push(`overdue HR tasks: ${taskList}`);
  }
  return `Give me a quick action plan for my pending HR approvals and overdue HR tasks: ${parts.join("; ")}.`;
}

