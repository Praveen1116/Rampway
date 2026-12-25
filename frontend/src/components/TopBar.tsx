import { MessageSquare, Shield } from "lucide-react";
import type { Employee, ToastMessage } from "../types";
import { DueNotifications } from "./DueNotifications";

interface TopBarProps {
  demoUsers: Employee[];
  currentUser: Employee | null;
  refreshTick: number;
  dismissedToastUsers: Set<string>;
  onDismissDueToast: (userId: string) => void;
  onSwitchUser: (userId: string) => void;
  onOpenCopilot: () => void;
  onPlanWithCopilot: (promptText: string) => void;
  onOpenActionQueue: () => void;
  onDataChanged?: () => void;
  onToast?: (kind: ToastMessage["kind"], text: string) => void;
}

const ROLE_LABELS: Record<string, string> = {
  hr: "HR",
  manager: "Manager",
  joiner: "Joiner",
};

export function TopBar({
  demoUsers,
  currentUser,
  refreshTick,
  dismissedToastUsers,
  onDismissDueToast,
  onSwitchUser,
  onOpenCopilot,
  onPlanWithCopilot,
  onOpenActionQueue,
  onDataChanged,
  onToast,
}: TopBarProps) {
  const hrUsers = demoUsers.filter((u) => u.role_type === "hr");
  const managerUsers = demoUsers.filter((u) => u.role_type === "manager");
  const joinerUsers = demoUsers.filter((u) => u.role_type === "joiner");

  return (
    <header className="sticky top-0 z-30 border-b border-[#E7E5E4] bg-[#FAFAF9]/95">
      <div className="mx-auto flex h-16 max-w-[1280px] items-center justify-between gap-4 px-6">
        <div className="flex items-center gap-3 min-w-0">
          <div className="flex items-center gap-2.5">
            <span
              className="inline-block h-2.5 w-2.5 rounded-full bg-[#C2410C]"
              aria-hidden="true"
            />
            <span className="text-[16px] font-semibold tracking-[-0.02em] text-[#1C1917]">
              Rampway
            </span>
          </div>
          <span className="hidden sm:inline-flex items-center gap-1.5 rounded-full border border-[#E7E5E4] bg-[#FFFFFF] px-2.5 py-0.5 text-[11px] font-medium text-[#78716C]">
            <Shield className="h-3 w-3 text-[#78716C]" />
            Demo Mode · SSO/JWT in Prod
          </span>
        </div>

        <div className="flex items-center gap-2.5">
          {demoUsers.length > 0 && currentUser && (
            <div className="flex items-center gap-2">
              <label
                htmlFor="demo-user-switcher"
                className="hidden md:inline text-[12px] font-medium text-[#78716C]"
              >
                Viewing as
              </label>
              <select
                id="demo-user-switcher"
                value={currentUser.id}
                onChange={(e) => onSwitchUser(e.target.value)}
                className="rw-input max-w-[260px] pr-8 text-[13px] font-medium bg-[#FFFFFF]"
              >
                <optgroup label="HR Team">
                  {hrUsers.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name} — {ROLE_LABELS[u.role_type]} ({u.entity})
                    </option>
                  ))}
                </optgroup>
                <optgroup label="Hiring Managers">
                  {managerUsers.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name} — {ROLE_LABELS[u.role_type]} ({u.entity})
                    </option>
                  ))}
                </optgroup>
                <optgroup label="New Joiners">
                  {joinerUsers.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name} — {ROLE_LABELS[u.role_type]} ({u.entity})
                    </option>
                  ))}
                </optgroup>
              </select>
            </div>
          )}

          <DueNotifications
            currentUser={currentUser}
            refreshTick={refreshTick}
            dismissedToastUsers={dismissedToastUsers}
            onDismissDueToast={onDismissDueToast}
            onOpenCopilot={onOpenCopilot}
            onPlanWithCopilot={onPlanWithCopilot}
            onOpenActionQueue={onOpenActionQueue}
            onDataChanged={onDataChanged}
            onToast={onToast}
          />

          <button type="button" onClick={onOpenCopilot} className="rw-btn-ghost">
            <MessageSquare className="h-3.5 w-3.5 text-[#57534E]" />
            <span>Ask Copilot</span>
          </button>
        </div>
      </div>
    </header>
  );
}

