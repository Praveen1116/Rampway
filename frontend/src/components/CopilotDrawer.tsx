import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Eye, EyeOff, Send, Trash2, X } from "lucide-react";
import { ApiError, api } from "../api";
import { formatLabel, getTodayIST } from "../utils/format";
import type { CopilotResponse, Employee, RoleType } from "../types";

export interface CopilotAutoPrompt {
  nonce: number;
  text: string;
  userId: string;
}

interface CopilotDrawerProps {
  open: boolean;
  currentUser: Employee | null;
  autoPrompt: CopilotAutoPrompt | null;
  onAutoPromptConsumed: () => void;
  onClose: () => void;
}

const QUICK_PROMPTS: Record<RoleType, string[]> = {
  joiner: [
    "What should I finish next?",
    "What did I do today?",
    "What are the Day-1 office timings and dress code?",
    "When does sensitive system access unlock?",
    "How do Snapdeal, Unicommerce, and Stellaro connect?",
  ],
  manager: [
    "Which of my direct reports are blocked?",
    "What did I do today?",
    "What is the IT access SLA for GitHub and Jira?",
    "What is the POSH Week-1 mandate?",
  ],
  hr: [
    "Who needs attention most this week?",
    "What did I do today?",
    "What is the official IC/POSH reporting contact?",
    "How do I file a POSH complaint?",
  ],
};

interface MessageEntry {
  id: number;
  question: string;
  response: CopilotResponse;
}

function storageKey(userId: string): string {
  return `rampway_copilot_${userId}_${getTodayIST()}`;
}

function loadHistory(userId: string): MessageEntry[] {
  try {
    const raw = localStorage.getItem(storageKey(userId));
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function saveHistory(userId: string, entries: MessageEntry[]): void {
  try {
    localStorage.setItem(storageKey(userId), JSON.stringify(entries));
  } catch {
    // Ignore storage quota errors gracefully
  }
}

export function CopilotDrawer({
  open,
  currentUser,
  autoPrompt,
  onAutoPromptConsumed,
  onClose,
}: CopilotDrawerProps) {
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [history, setHistory] = useState<MessageEntry[]>([]);
  const [expandedPromptId, setExpandedPromptId] = useState<number | null>(null);

  const activeUserIdRef = useRef<string | null>(null);
  const reqSeqRef = useRef(0);
  const handledNonceRef = useRef<number | null>(null);

  // Strict per-user isolation: whenever active user changes, reset transient state & load ONLY their saved messages for today (IST)
  useEffect(() => {
    const uid = currentUser?.id ?? null;
    activeUserIdRef.current = uid;
    reqSeqRef.current += 1; // Invalidate any in-flight request from previous user
    setInput("");
    setLoading(false);
    setError(null);
    setExpandedPromptId(null);
    setHistory(uid ? loadHistory(uid) : []);
  }, [currentUser?.id]);

  const ask = async (questionText: string, userOverride?: Employee) => {
    const user = userOverride ?? currentUser;
    const q = questionText.trim();
    if (!user || !q) return;

    const myReqSeq = ++reqSeqRef.current;
    const targetUserId = user.id;
    setLoading(true);
    setError(null);

    try {
      const res = await api.askCopilot(
        {
          question: q,
          employee_id: user.role_type === "joiner" ? user.id : null,
        },
        targetUserId
      );

      const entry: MessageEntry = { id: Date.now() + myReqSeq, question: q, response: res };
      // Always persist strictly to the initiating user's daily key
      const existing = loadHistory(targetUserId);
      const updated = [entry, ...existing];
      saveHistory(targetUserId, updated);

      // Only update visible UI if the user hasn't switched away
      if (activeUserIdRef.current === targetUserId && reqSeqRef.current === myReqSeq) {
        setHistory(updated);
        setInput("");
      }
    } catch (err) {
      if (activeUserIdRef.current === targetUserId && reqSeqRef.current === myReqSeq) {
        const msg =
          err instanceof ApiError ? `${err.status}: ${err.message}` : "Copilot request failed";
        setError(msg);
      }
    } finally {
      if (activeUserIdRef.current === targetUserId && reqSeqRef.current === myReqSeq) {
        setLoading(false);
      }
    }
  };

  // Once-only auto-send guarded by unique nonce (immune to StrictMode / re-renders)
  useEffect(() => {
    if (!open || !currentUser || !autoPrompt) return;
    if (autoPrompt.userId !== currentUser.id) {
      onAutoPromptConsumed();
      return;
    }
    if (handledNonceRef.current === autoPrompt.nonce) return;

    handledNonceRef.current = autoPrompt.nonce;
    onAutoPromptConsumed();
    void ask(autoPrompt.text, currentUser);
  }, [open, currentUser?.id, autoPrompt, onAutoPromptConsumed]);

  if (!open || !currentUser) return null;

  const chips = QUICK_PROMPTS[currentUser.role_type] || QUICK_PROMPTS.joiner;

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (loading) return;
    void ask(input);
  };

  const handleClearToday = () => {
    try {
      localStorage.removeItem(storageKey(currentUser.id));
    } catch {
      // Ignore storage errors
    }
    reqSeqRef.current += 1;
    setLoading(false);
    setError(null);
    setExpandedPromptId(null);
    setHistory([]);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-[#1C1917]/25"
      role="dialog"
      aria-modal="true"
      aria-label="Rampway Copilot"
    >
      <div className="flex h-full w-full max-w-[460px] flex-col border-l border-[#E7E5E4] bg-[#FFFFFF]">
        {/* Header */}
        <div className="flex items-center justify-between gap-2 border-b border-[#E7E5E4] px-6 py-4">
          <div className="min-w-0">
            <h2 className="text-[15px] font-semibold text-[#1C1917]">Rampway Copilot</h2>
            <p className="truncate text-[12px] text-[#78716C]">
              Live role-scoped data + 5 policy PDFs · Viewing as {currentUser.name} ({formatLabel(currentUser.role_type)})
            </p>
          </div>
          <div className="flex shrink-0 items-center gap-1.5">
            {history.length > 0 && (
              <button
                type="button"
                onClick={handleClearToday}
                className="rw-btn-ghost px-2.5 py-1.5 text-[12px]"
                aria-label="Clear today's Copilot history"
              >
                <Trash2 className="h-3 w-3 text-[#57534E]" />
                Clear
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              className="rw-btn-ghost p-1.5"
              aria-label="Close Copilot"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto overflow-x-hidden p-6 space-y-5">
          {/* Quick Prompts */}
          <div className="space-y-2">
            <div className="text-[11.5px] font-medium uppercase tracking-[0.04em] text-[#78716C]">
              Suggested prompts
            </div>
            <div className="flex flex-wrap gap-2">
              {chips.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  disabled={loading}
                  onClick={() => ask(prompt)}
                  className="rounded-lg border border-[#E7E5E4] bg-[#FAFAF9] px-3 py-1.5 text-left text-[12px] text-[#57534E] hover:border-[#D6D3D1] hover:text-[#1C1917]"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>

          {error && (
            <div className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-[12.5px] text-[#991B1B]">
              {error}
            </div>
          )}

          {loading && (
            <div className="rounded-xl border border-[#E7E5E4] bg-[#FAFAF9] px-4 py-3 text-[12.5px] text-[#78716C]">
              Searching policy PDFs with Hybrid RAG…
            </div>
          )}

          {/* Conversation entries */}
          {history.map((entry) => {
            const { response } = entry;
            const showPrompt = expandedPromptId === entry.id;
            const isIntro = (response.mode as string) === "assistant_intro";
            const isBlocked = (response.mode as string) === "injection_blocked";
            const modeLabel = isIntro ? "assistant" : response.mode;
            return (
              <div key={entry.id} className="min-w-0 space-y-3 rounded-xl border border-[#E7E5E4] p-4">
                <div className="min-w-0 break-words [overflow-wrap:anywhere] text-[12.5px] font-medium text-[#1C1917]">
                  {entry.question}
                </div>

                {response.safety_escalated && (
                  <div className="flex items-start gap-2.5 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2.5 text-[12px] text-[#991B1B]">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                    <div>
                      <div className="font-semibold">Direct HR / IC Safety Escalation</div>
                      <div>LLM advice bypassed by safety guardrail. Contact IC directly.</div>
                    </div>
                  </div>
                )}

                <p className="min-w-0 whitespace-pre-wrap break-words [overflow-wrap:anywhere] text-[13px] leading-relaxed text-[#57534E]">
                  {(response.answer || "").trim() ||
                    "No response text was generated for this request. Please try again or rephrase your question."}
                </p>

                <div className="flex min-w-0 flex-wrap items-center gap-1.5 border-t border-[#E7E5E4] pt-3">
                  <span
                    className={
                      response.safety_escalated
                        ? "rw-badge rw-badge-danger"
                        : isBlocked
                          ? "rw-badge rw-badge-warning"
                          : response.mode === "groq_live"
                            ? "rw-badge rw-badge-success"
                            : response.mode === "fallback_live"
                              ? "rw-badge rw-badge-accent"
                              : "rw-badge"
                    }
                  >
                    {modeLabel}
                  </span>
                  {response.citations.map((c, idx) => (
                    <span
                      key={idx}
                      className="rw-badge rw-tabular max-w-full whitespace-normal break-words [overflow-wrap:anywhere]"
                    >
                      {c.source_file} · p.{c.page}
                    </span>
                  ))}
                  {!response.safety_escalated && !isIntro && !isBlocked && (
                    <button
                      type="button"
                      onClick={() => setExpandedPromptId(showPrompt ? null : entry.id)}
                      className="ml-auto inline-flex items-center gap-1 text-[11.5px] font-medium text-[#57534E] hover:text-[#1C1917]"
                    >
                      {showPrompt ? <EyeOff className="h-3 w-3" /> : <Eye className="h-3 w-3" />}
                      {showPrompt ? "Hide Masked Prompt" : "View Masked Prompt"}
                    </button>
                  )}
                </div>

                {showPrompt && !response.safety_escalated && !isIntro && !isBlocked && (
                  <pre className="min-w-0 max-h-56 overflow-y-auto whitespace-pre-wrap break-words [overflow-wrap:anywhere] rounded-lg border border-[#E7E5E4] bg-[#FAFAF9] p-3 font-mono text-[11px] text-[#57534E]">
                    {response.masked_prompt_preview}
                  </pre>
                )}
              </div>
            );
          })}
        </div>

        {/* Input */}
        <form onSubmit={handleSubmit} className="border-t border-[#E7E5E4] bg-[#FAFAF9] p-4">
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask about policies, SLAs, or your tasks…"
              className="rw-input flex-1 bg-[#FFFFFF]"
            />
            <button type="submit" disabled={loading || !input.trim()} className="rw-btn-primary">
              <Send className="h-3.5 w-3.5" />
              Ask
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
