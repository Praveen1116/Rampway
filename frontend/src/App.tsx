import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, X } from "lucide-react";
import { ApiError, api } from "./api";
import { type CopilotAutoPrompt, CopilotDrawer } from "./components/CopilotDrawer";
import { HRView } from "./components/HRView";
import { JoinerView } from "./components/JoinerView";
import { ManagerView } from "./components/ManagerView";
import { TopBar } from "./components/TopBar";
import type { Employee, ToastMessage } from "./types";

const DEMO_USER_SESSION_KEY = "rampway_demo_user_id";

export function App() {
  const [demoUsers, setDemoUsers] = useState<Employee[]>([]);
  const [currentUserId, setCurrentUserId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [bootError, setBootError] = useState<string | null>(null);
  const [copilotOpen, setCopilotOpen] = useState(false);
  const [autoPrompt, setAutoPrompt] = useState<CopilotAutoPrompt | null>(null);
  const autoPromptNonceRef = useRef(0);
  const [toasts, setToasts] = useState<ToastMessage[]>([]);
  const [refreshTick, setRefreshTick] = useState(0);
  const [hrTabRequest, setHrTabRequest] = useState<{ tab: "queue"; seq: number } | null>(null);
  const [dismissedToastUsers, setDismissedToastUsers] = useState<Set<string>>(() => new Set());

  const dismissDueToast = useCallback((userId: string) => {
    setDismissedToastUsers((prev) => {
      if (prev.has(userId)) return prev;
      const next = new Set(prev);
      next.add(userId);
      return next;
    });
  }, []);

  const bumpRefresh = useCallback(() => {
    setRefreshTick((n) => n + 1);
  }, []);

  const openCopilotEmpty = useCallback(() => {
    setAutoPrompt(null);
    setCopilotOpen(true);
  }, []);

  const openCopilotWithPlan = useCallback(
    (promptText: string) => {
      if (!currentUserId) return;
      autoPromptNonceRef.current += 1;
      setAutoPrompt({
        nonce: autoPromptNonceRef.current,
        text: promptText,
        userId: currentUserId,
      });
      setCopilotOpen(true);
    },
    [currentUserId]
  );

  const clearAutoPrompt = useCallback(() => {
    setAutoPrompt(null);
  }, []);

  const addToast = useCallback((kind: ToastMessage["kind"], text: string) => {
    const id = Date.now() + Math.floor(Math.random() * 1000);
    setToasts((prev) => [...prev.slice(-2), { id, kind, text }]);
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4000);
  }, []);

  const reloadDemoUsers = useCallback(async () => {
    try {
      const users = await api.getDemoUsers();
      setDemoUsers(users);
    } catch {
      // Keep existing list on transient error
    }
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      setLoading(true);
      setBootError(null);
      try {
        const users = await api.getDemoUsers();
        if (!active) return;
        setDemoUsers(users);
        let savedId: string | null = null;
        try {
          savedId = window.sessionStorage.getItem(DEMO_USER_SESSION_KEY);
        } catch {
          savedId = null;
        }
        const restoredUser = savedId ? users.find((u) => u.id === savedId) : undefined;
        // Default to HR Lead (Ananya), first HR user, or first available user
        const defaultUser =
          restoredUser ||
          users.find((u) => u.id === "hr_ananya") ||
          users.find((u) => u.role_type === "hr") ||
          users[0] ||
          null;
        if (savedId && !restoredUser) {
          try {
            window.sessionStorage.removeItem(DEMO_USER_SESSION_KEY);
          } catch {
            // Ignore storage errors
          }
        }
        setCurrentUserId(defaultUser ? defaultUser.id : null);
      } catch (err) {
        if (!active) return;
        const msg =
          err instanceof ApiError
            ? err.message
            : "Could not load Rampway demo users from backend.";
        setBootError(msg);
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const currentUser = demoUsers.find((u) => u.id === currentUserId) || null;

  return (
    <div className="min-h-screen bg-[#FAFAF9] text-[#1C1917]">
      <TopBar
        demoUsers={demoUsers}
        currentUser={currentUser}
        refreshTick={refreshTick}
        dismissedToastUsers={dismissedToastUsers}
        onDismissDueToast={dismissDueToast}
        onSwitchUser={(id) => {
          try {
            window.sessionStorage.setItem(DEMO_USER_SESSION_KEY, id);
          } catch {
            // Ignore storage errors
          }
          setAutoPrompt(null);
          setCopilotOpen(false);
          setCurrentUserId(id);
        }}
        onOpenCopilot={openCopilotEmpty}
        onPlanWithCopilot={openCopilotWithPlan}
        onOpenActionQueue={() => {
          setHrTabRequest({ tab: "queue", seq: Date.now() });
        }}
        onDataChanged={bumpRefresh}
        onToast={addToast}
      />

      <main className="mx-auto max-w-[1280px] px-6 py-8">
        {loading && (
          <div className="rw-card text-[13px] text-[#78716C]">Loading Rampway…</div>
        )}

        {!loading && bootError && (
          <div className="rw-card border-[#FECACA] bg-[#FEF2F2] text-[#991B1B]">
            <div className="flex items-start gap-3">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <div className="space-y-1">
                <div className="font-semibold">Backend Connection Unavailable</div>
                <p className="text-[13px]">{bootError}</p>
                <p className="font-mono text-[12px] text-[#7F1D1D]">
                  Start FastAPI: .venv/bin/uvicorn backend.main:app --reload --port 8000
                </p>
              </div>
            </div>
          </div>
        )}

        {!loading && !bootError && currentUser && (
          <>
            {currentUser.role_type === "joiner" && (
              <JoinerView
                currentUser={currentUser}
                onToast={addToast}
                onOpenCopilot={openCopilotEmpty}
                onPlanWithCopilot={openCopilotWithPlan}
                onDataChanged={bumpRefresh}
              />
            )}
            {currentUser.role_type === "manager" && (
              <ManagerView
                currentUser={currentUser}
                onToast={addToast}
                onOpenCopilot={openCopilotEmpty}
                onPlanWithCopilot={openCopilotWithPlan}
                onDataChanged={bumpRefresh}
                refreshTick={refreshTick}
              />
            )}
            {currentUser.role_type === "hr" && (
              <HRView
                currentUser={currentUser}
                onToast={addToast}
                onDataChanged={bumpRefresh}
                onUsersChanged={reloadDemoUsers}
                refreshTick={refreshTick}
                tabRequest={hrTabRequest}
              />
            )}
          </>
        )}
      </main>

      <CopilotDrawer
        open={copilotOpen}
        currentUser={currentUser}
        autoPrompt={autoPrompt}
        onAutoPromptConsumed={clearAutoPrompt}
        onClose={() => setCopilotOpen(false)}
      />

      {/* Clean non-intrusive toast stack */}
      {toasts.length > 0 && (
        <div className="fixed bottom-5 right-5 z-50 flex w-full max-w-sm flex-col gap-2">
          {toasts.map((t) => {
            const cls =
              t.kind === "success"
                ? "border-[#D9F99D] bg-[#F7FEE7] text-[#3F6212]"
                : t.kind === "warning"
                  ? "border-[#FDE68A] bg-[#FFFBEB] text-[#92400E]"
                  : t.kind === "danger"
                    ? "border-[#FECACA] bg-[#FEF2F2] text-[#991B1B]"
                    : "border-[#E7E5E4] bg-[#FFFFFF] text-[#1C1917]";
            return (
              <div
                key={t.id}
                className={`flex items-center justify-between gap-3 rounded-lg border px-4 py-2.5 text-[12.5px] font-medium ${cls}`}
              >
                <div className="flex items-center gap-2 min-w-0">
                  {t.kind === "success" && <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />}
                  {(t.kind === "warning" || t.kind === "danger") && (
                    <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                  )}
                  <span className="truncate">{t.text}</span>
                </div>
                <button
                  type="button"
                  onClick={() => setToasts((prev) => prev.filter((x) => x.id !== t.id))}
                  aria-label="Dismiss notification"
                  className="shrink-0 opacity-70 hover:opacity-100"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
