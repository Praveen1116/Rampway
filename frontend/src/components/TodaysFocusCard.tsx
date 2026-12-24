import { MessageSquare } from "lucide-react";
import type { FocusReason, FocusTaskItem } from "../utils/priority";

interface TodaysFocusCardProps {
  items: FocusTaskItem[];
  subtitle?: string;
  showEmployeeName?: boolean;
  onOpenCopilot: () => void;
  onPlanWithCopilot?: () => void;
}

const REASON_BADGE: Record<FocusReason, string> = {
  "Compliance Lock": "rw-badge rw-badge-danger",
  Overdue: "rw-badge rw-badge-danger",
  "First Win": "rw-badge rw-badge-accent",
  "Due Soon": "rw-badge rw-badge-warning",
};

export function TodaysFocusCard({
  items,
  subtitle,
  showEmployeeName = false,
  onOpenCopilot,
  onPlanWithCopilot,
}: TodaysFocusCardProps) {
  return (
    <section className="rw-card space-y-3">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h3 className="text-[14px] font-semibold text-[#1C1917]">Today's Focus</h3>
          {subtitle && <p className="text-[12px] text-[#78716C]">{subtitle}</p>}
        </div>
        <span className="rw-badge rw-tabular">{items.length}</span>
      </div>

      {items.length === 0 ? (
        <p className="rounded-lg border border-[#E7E5E4] bg-[#FAFAF9] px-3.5 py-3 text-[12.5px] text-[#57534E]">
          All caught up on your action items.
        </p>
      ) : (
        <ul className="divide-y divide-[#E7E5E4]">
          {items.map(({ task, employeeName, reason }) => (
            <li key={task.id} className="space-y-1.5 py-2.5 first:pt-1 last:pb-1">
              <div className="flex items-start justify-between gap-2">
                <span className="text-[13px] font-medium leading-snug text-[#1C1917]">
                  {task.title}
                </span>
                <span className={`${REASON_BADGE[reason]} shrink-0`}>{reason}</span>
              </div>
              <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11.5px] text-[#78716C] rw-tabular">
                {showEmployeeName && employeeName && (
                  <span className="font-medium text-[#57534E]">{employeeName}</span>
                )}
                <span>
                  {task.overdue_days > 0
                    ? `Overdue ${task.overdue_days}d · due ${task.due_date}`
                    : `Due ${task.due_date}`}
                </span>
              </div>
            </li>
          ))}
        </ul>
      )}

      <div className="border-t border-[#E7E5E4] pt-2.5">
        <button
          type="button"
          onClick={() => {
            if (items.length > 0 && onPlanWithCopilot) {
              onPlanWithCopilot();
            } else {
              onOpenCopilot();
            }
          }}
          className="inline-flex items-center gap-1.5 text-[12px] font-medium text-[#57534E] hover:text-[#1C1917]"
        >
          <MessageSquare className="h-3 w-3" />
          <span>{items.length > 0 && onPlanWithCopilot ? "Plan with Copilot" : "Ask Copilot"}</span>
        </button>
      </div>
    </section>
  );
}

