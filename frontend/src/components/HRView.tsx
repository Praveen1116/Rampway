import { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  AlertTriangle,
  BookOpen,
  Calendar,
  Check,
  Database,
  FileText,
  GitBranch,
  Lock,
  Mail,
  Plus,
  RefreshCw,
  ShieldCheck,
  Unlock,
  Upload,
  X,
} from "lucide-react";
import { ApiError, api } from "../api";
import { formatIST, formatLabel } from "../utils/format";
import type {
  AIReview,
  ActionQueueItem,
  AuditLog,
  BundledDigest,
  Employee,
  HROverview,
  MCPConnector,
  MCPToolsResponse,
  NotionSyncResult,
  Phase,
  Pillar,
  PolicyDoc,
  OwnerType,
  ToastMessage,
} from "../types";

interface HRViewProps {
  currentUser: Employee;
  onToast: (kind: ToastMessage["kind"], text: string) => void;
  onDataChanged: () => void;
  tabRequest?: { tab: "queue"; seq: number } | null;
}

type HRTab = "overview" | "queue" | "audit" | "policies" | "mcp" | "builder";

const TABS: Array<{ key: HRTab; label: string }> = [
  { key: "overview", label: "Overview" },
  { key: "queue", label: "Action Queue" },
  { key: "audit", label: "Audit & Governance" },
  { key: "policies", label: "Policy Docs" },
  { key: "mcp", label: "MCP Hub" },
  { key: "builder", label: "Journey Builder" },
];

const CONNECTOR_ICONS: Record<string, typeof Mail> = {
  notion: FileText,
  email: Mail,
  hrms: Database,
  lms: BookOpen,
  calendar: Calendar,
  github: GitBranch,
};

const PHASE_LABELS: Record<string, string> = {
  pre_joining: "Pre-Joining",
  onboarding: "Day 1–30",
  post_onboarding: "Day 30–90",
};

interface RolePreset {
  label: string;
  taskKey: string;
  title: string;
  description: string;
  phase: Phase;
  timelineLabel: string;
  pillar: Pillar;
  ownerType: OwnerType;
  slaDays: number;
}

const ROLE_PRESETS: Record<string, RolePreset> = {
  "Product Engineer": {
    label: "Product Engineer",
    taskKey: "product_analytics_deepdive",
    title: "Product Funnel & Telemetry Walkthrough",
    description: "Review activation funnel metrics, experiment tracking, and event schema standards.",
    phase: "onboarding",
    timelineLabel: "Day 12-16",
    pillar: "build",
    ownerType: "joiner",
    slaDays: 16,
  },
  "Software Engineer": {
    label: "Software Engineer",
    taskKey: "swe_observability_runbook",
    title: "Production Observability & On-Call Runbook",
    description: "Walk through service dashboards, alert routing, and incident rollback playbooks.",
    phase: "onboarding",
    timelineLabel: "Day 14-18",
    pillar: "build",
    ownerType: "joiner",
    slaDays: 18,
  },
  "Customer Success Associate": {
    label: "Customer Success Associate",
    taskKey: "cs_ndr_escalation_drill",
    title: "NDR & Carrier Escalation Shadow Drill",
    description: "Walk through two live merchant delivery escalations and SLA handoff workflows.",
    phase: "onboarding",
    timelineLabel: "Day 10-14",
    pillar: "connect",
    ownerType: "joiner",
    slaDays: 14,
  },
  "Talent Acquisition Associate": {
    label: "Talent Acquisition Associate",
    taskKey: "ta_hiring_bar_calibration",
    title: "Hiring Bar & Scorecard Calibration Session",
    description: "Review structured interview rubrics and debounce candidate feedback loops with hiring leads.",
    phase: "onboarding",
    timelineLabel: "Day 10-15",
    pillar: "connect",
    ownerType: "joiner",
    slaDays: 15,
  },
  "People Operations Associate": {
    label: "People Operations Associate",
    taskKey: "po_hris_audit_checklist",
    title: "HRIS Data Quality & Compliance Audit",
    description: "Run a sample PII minimization and Day-1 documentation completeness check.",
    phase: "onboarding",
    timelineLabel: "Day 8-12",
    pillar: "understand",
    ownerType: "joiner",
    slaDays: 12,
  },
  all: {
    label: "All Roles",
    taskKey: "cross_entity_coffee_chat",
    title: "Cross-Entity Ecosystem Coffee Chat",
    description: "Connect with one peer from another AceVector entity to map shared customer workflows.",
    phase: "onboarding",
    timelineLabel: "Day 10-20",
    pillar: "connect",
    ownerType: "joiner",
    slaDays: 20,
  },
};

export function HRView({ currentUser, onToast, onDataChanged, tabRequest }: HRViewProps) {
  const [tab, setTab] = useState<HRTab>("overview");
  const [overview, setOverview] = useState<HROverview | null>(null);
  const [queue, setQueue] = useState<ActionQueueItem[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLog[]>([]);
  const [policies, setPolicies] = useState<PolicyDoc[]>([]);
  const [connectors, setConnectors] = useState<MCPConnector[]>([]);
  const [mcpTools, setMcpTools] = useState<MCPToolsResponse | null>(null);
  const [allUsers, setAllUsers] = useState<Employee[]>([]);
  const [loading, setLoading] = useState(true);

  // Policy Docs upload state
  const [policyReplaceTarget, setPolicyReplaceTarget] = useState<string>("");
  const [policyFile, setPolicyFile] = useState<File | null>(null);
  const [uploadingPolicy, setUploadingPolicy] = useState(false);
  const [policyFeedback, setPolicyFeedback] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const [policyInputKey, setPolicyInputKey] = useState(0);

  const [activeReview, setActiveReview] = useState<AIReview | null>(null);
  const [activeDigest, setActiveDigest] = useState<BundledDigest | null>(null);
  const [activeNotion, setActiveNotion] = useState<NotionSyncResult | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [queueError, setQueueError] = useState<string | null>(null);
  const [notionTarget, setNotionTarget] = useState<{ id: string; name: string } | null>(null);
  const [notionNote, setNotionNote] = useState("");

  // Journey Builder state
  const [taskKey, setTaskKey] = useState("product_analytics_deepdive");
  const [title, setTitle] = useState("Product Funnel & Telemetry Walkthrough");
  const [description, setDescription] = useState(
    "Review activation funnel metrics, experiment tracking, and event schema standards."
  );
  const [phase, setPhase] = useState<Phase>("onboarding");
  const [timelineLabel, setTimelineLabel] = useState("Day 12-16");
  const [pillar, setPillar] = useState<Pillar>("build");
  const [ownerType, setOwnerType] = useState<OwnerType>("joiner");
  const [targetRole, setTargetRole] = useState("Product Engineer");
  const [slaDays, setSlaDays] = useState(16);
  const [isCompliance, setIsCompliance] = useState(false);
  const [isFirstWin, setIsFirstWin] = useState(false);
  const [creatingTpl, setCreatingTpl] = useState(false);

  const loadAll = async () => {
    setLoading(true);
    try {
      const [ov, q, logs, mcp, toolsRes, users, pols] = await Promise.all([
        api.getHROverview(currentUser.id),
        api.getActionQueue(currentUser.id),
        api.getAuditLogs(currentUser.id),
        api.getMCPStatus(),
        api.getMCPTools().catch((err) => ({
          server: "rampway-mcp",
          protocol: "mcp",
          transport: "stdio",
          tools: [],
          error: err instanceof Error ? err.message : "Failed to discover MCP tools",
        })),
        api.getDemoUsers(),
        api.getPolicies(currentUser.id),
      ]);
      setOverview(ov);
      setQueue(q);
      setAuditLogs(logs);
      setConnectors(mcp);
      setMcpTools(toolsRes);
      setAllUsers(users);
      setPolicies(pols);
    } catch (err) {
      const msg = err instanceof ApiError ? `${err.status}: ${err.message}` : "Failed to load HR data";
      onToast("danger", msg);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadAll();
  }, [currentUser.id]);

  useEffect(() => {
    if (tabRequest?.tab) {
      setTab(tabRequest.tab);
    }
  }, [tabRequest]);

  const handleRunReview = async (empId: string) => {
    setBusyId(`rev:${empId}`);
    try {
      const res = await api.runAIReview(empId, currentUser.id);
      setActiveReview(res);
      onToast("success", `AI Review queued (#${res.action_id}) · ${res.risk_level}`);
      await loadAll();
      onDataChanged();
    } catch (err) {
      const msg = err instanceof ApiError ? `${err.status}: ${err.message}` : "Review failed";
      onToast("danger", msg);
    } finally {
      setBusyId(null);
    }
  };

  const handleDigest = async (managerId: string) => {
    setBusyId(`dig:${managerId}`);
    try {
      const res = await api.runBundledDigest(managerId, currentUser.id);
      setActiveDigest(res);
      onToast("success", `Bundled digest queued for ${res.manager_name} (${res.email_count} email)`);
      await loadAll();
      onDataChanged();
    } catch (err) {
      const msg = err instanceof ApiError ? `${err.status}: ${err.message}` : "Digest failed";
      onToast("danger", msg);
    } finally {
      setBusyId(null);
    }
  };

  const openNotionModal = (empId: string, empName: string) => {
    setNotionTarget({ id: empId, name: empName });
    setNotionNote("");
  };

  const handleNotionSync = async () => {
    if (!notionTarget) return;
    const empId = notionTarget.id;
    setBusyId(`notion:${empId}`);
    try {
      const res = await api.syncBriefToNotion(empId, currentUser.id, notionNote);
      setActiveNotion(res);
      setNotionTarget(null);
      setNotionNote("");
      onToast("success", `Notion brief ${res.status}`);
      await loadAll();
    } catch (err) {
      const msg = err instanceof ApiError ? `${err.status}: ${err.message}` : "Sync failed";
      onToast("danger", msg);
    } finally {
      setBusyId(null);
    }
  };

  const handleNudgeJoiner = async (empId: string, empName: string) => {
    setBusyId(`nudge:${empId}`);
    try {
      const res = await api.nudgeJoiner(empId, currentUser.id);
      if (res.status === "skipped") {
        onToast("neutral", res.message || `No pending joiner-owned tasks for ${empName}`);
      } else {
        onToast("success", res.message || `Nudge queued for ${empName}`);
        await loadAll();
        onDataChanged();
      }
    } catch (err) {
      const msg = err instanceof ApiError ? `${err.status}: ${err.message}` : "Nudge failed";
      onToast("danger", msg);
    } finally {
      setBusyId(null);
    }
  };

  const handleApprove = async (actionId: number) => {
    setBusyId(`app:${actionId}`);
    setQueueError(null);
    try {
      const res = await api.approveAction(actionId, currentUser.id);
      onToast("success", `Action #${actionId} approved · Email MCP: ${res.mcp_result.status}`);
      await loadAll();
      onDataChanged();
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Email send failed";
      setQueueError(`Action #${actionId} failed to send: ${msg}`);
      onToast("danger", `Action #${actionId} failed to send`);
      await loadAll();
      onDataChanged();
    } finally {
      setBusyId(null);
    }
  };

  const handleDismiss = async (actionId: number) => {
    setBusyId(`dis:${actionId}`);
    setQueueError(null);
    try {
      await api.dismissAction(actionId, currentUser.id);
      onToast("neutral", `Action #${actionId} dismissed`);
      await loadAll();
      onDataChanged();
    } catch (err) {
      const msg = err instanceof ApiError ? `${err.status}: ${err.message}` : "Dismiss failed";
      onToast("danger", msg);
    } finally {
      setBusyId(null);
    }
  };

  const handleUploadPolicy = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!policyFile) {
      setPolicyFeedback({ kind: "error", text: "Select a .pdf file to upload." });
      return;
    }
    setUploadingPolicy(true);
    setPolicyFeedback(null);
    try {
      const res = await api.uploadPolicyPdf(
        policyFile,
        currentUser.id,
        policyReplaceTarget || undefined
      );
      const summary =
        res.deleted_chunks > 0 || res.replaced_file
          ? `Policy updated (${res.source_file}) — Rampway Copilot is now using the latest version.`
          : `Policy added (${res.source_file}) — Rampway Copilot is now using it for answers and guidance.`;
      setPolicyFeedback({ kind: "success", text: summary });
      setPolicyFile(null);
      setPolicyReplaceTarget("");
      setPolicyInputKey((k) => k + 1);
      onToast("success", summary);
      await loadAll();
      onDataChanged();
    } catch (err) {
      const msg =
        err instanceof ApiError ? err.message : "Failed to upload and index policy PDF.";
      setPolicyFeedback({ kind: "error", text: msg });
      onToast("danger", msg);
    } finally {
      setUploadingPolicy(false);
    }
  };

  const handleTargetRoleChange = (role: string) => {
    setTargetRole(role);
    const preset = ROLE_PRESETS[role];
    if (preset) {
      setTaskKey(preset.taskKey);
      setTitle(preset.title);
      setDescription(preset.description);
      setPhase(preset.phase);
      setTimelineLabel(preset.timelineLabel);
      setPillar(preset.pillar);
      setOwnerType(preset.ownerType);
      setSlaDays(preset.slaDays);
    }
  };

  const handleCreateTemplate = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreatingTpl(true);
    try {
      const res = await api.createTaskTemplate(
        {
          task_key: taskKey.trim().toLowerCase(),
          title: title.trim(),
          description: description.trim(),
          phase,
          timeline_label: timelineLabel.trim(),
          pillar,
          owner_type: ownerType,
          target_role: targetRole.trim(),
          sla_days: Number(slaDays),
          is_compliance: isCompliance,
          is_first_win: isFirstWin,
        },
        currentUser.id
      );
      onToast(
        "success",
        `Created "${res.title}" — assigned to ${res.assigned_employee_ids.length} joiner(s)`
      );
      await loadAll();
    } catch (err) {
      const msg = err instanceof ApiError ? `${err.status}: ${err.message}` : "Failed to create task";
      onToast("danger", msg);
    } finally {
      setCreatingTpl(false);
    }
  };

  const pendingQueueCount = queue.filter((q) => q.status === "pending_approval").length;

  const phaseChartData = overview
    ? Object.entries(overview.phase_breakdown).map(([k, v]) => ({
      name: PHASE_LABELS[k] || k,
      completed: v.completion_pct,
    }))
    : [];

  const deptChartData = overview
    ? Object.entries(overview.department_averages).map(([dept, v]) => ({
      department: dept,
      progress: v.avg_progress_pct,
      health: v.avg_health_score,
    }))
    : [];

  if (loading && !overview) {
    return <div className="rw-card h-48 animate-pulse bg-[#F5F5F4]" />;
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <section className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <span className="rw-badge">HR / People Operations</span>
            <span className="rw-badge rw-badge-accent">DPDP-Aligned Design (Demo)</span>
          </div>
          <h1 className="text-[24px] font-semibold tracking-[-0.02em] text-[#1C1917]">
            Organization Onboarding Ops
          </h1>
          <p className="text-[13.5px] text-[#57534E]">
            Monitor completion health, clear systemic bottlenecks, and approve agent-drafted actions.
          </p>
        </div>

        <button type="button" onClick={loadAll} className="rw-btn-ghost self-start sm:self-auto">
          <RefreshCw className="h-3.5 w-3.5 text-[#57534E]" />
          Refresh
        </button>
      </section>

      {/* Clean Underline Tabs */}
      <nav className="flex gap-6 overflow-x-auto border-b border-[#E7E5E4]">
        {TABS.map((t) => {
          const active = tab === t.key;
          return (
            <button
              key={t.key}
              type="button"
              onClick={() => setTab(t.key)}
              className={`relative whitespace-nowrap pb-3 text-[13.5px] font-medium transition-colors ${active ? "text-[#1C1917]" : "text-[#78716C] hover:text-[#57534E]"
                }`}
            >
              <span>{t.label}</span>
              {t.key === "queue" && pendingQueueCount > 0 && (
                <span className="ml-2 rounded-full bg-[#C2410C] px-1.5 py-0.5 text-[10.5px] font-semibold text-white rw-tabular">
                  {pendingQueueCount}
                </span>
              )}
              {active && (
                <span className="absolute inset-x-0 bottom-0 h-[2px] bg-[#1C1917]" />
              )}
            </button>
          );
        })}
      </nav>

      {/* === TAB: OVERVIEW === */}
      {tab === "overview" && overview && (
        <div className="space-y-6">
          <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rw-card">
              <div className="text-[12px] font-medium text-[#78716C]">Active Joiners</div>
              <div className="mt-2 text-[28px] font-semibold tracking-[-0.02em] text-[#1C1917] rw-tabular">
                {overview.total_joiners}
              </div>
            </div>
            <div className="rw-card">
              <div className="text-[12px] font-medium text-[#78716C]">Avg Progress</div>
              <div className="mt-2 text-[28px] font-semibold tracking-[-0.02em] text-[#1C1917] rw-tabular">
                {overview.avg_progress_pct}%
              </div>
            </div>
            <div className="rw-card">
              <div className="text-[12px] font-medium text-[#78716C]">Avg Health Score</div>
              <div className="mt-2 text-[28px] font-semibold tracking-[-0.02em] text-[#1C1917] rw-tabular">
                {overview.avg_health_score}
                <span className="ml-1 text-[14px] font-normal text-[#78716C]">/100</span>
              </div>
            </div>
            <div className="rw-card">
              <div className="text-[12px] font-medium text-[#78716C]">Sensitive Access Locked</div>
              <div className="mt-2 flex items-baseline gap-2">
                <span className="text-[28px] font-semibold tracking-[-0.02em] text-[#1C1917] rw-tabular">
                  {overview.locked_access_count}
                </span>
                {overview.locked_access_count > 0 && (
                  <span className="rw-badge rw-badge-danger">Compliance</span>
                )}
              </div>
            </div>
          </section>

          {/* Charts (monochrome charcoal / stone / terracotta) */}
          <section className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <div className="rw-card space-y-4">
              <div>
                <h2 className="text-[15px] font-semibold text-[#1C1917]">Phase Completion (%)</h2>
                <p className="text-[12px] text-[#78716C]">Across all 5 sample new joiners</p>
              </div>
              <div className="h-[220px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={phaseChartData} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E7E5E4" vertical={false} />
                    <XAxis dataKey="name" tick={{ fill: "#57534E", fontSize: 12 }} axisLine={false} tickLine={false} />
                    <YAxis domain={[0, 100]} tick={{ fill: "#78716C", fontSize: 11 }} axisLine={false} tickLine={false} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#FFFFFF",
                        border: "1px solid #E7E5E4",
                        borderRadius: "8px",
                        fontSize: "12px",
                      }}
                    />
                    <Bar dataKey="completed" fill="#1C1917" radius={[4, 4, 0, 0]} maxBarSize={48} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="rw-card space-y-4">
              <div>
                <h2 className="text-[15px] font-semibold text-[#1C1917]">Department Progress & Health</h2>
                <p className="text-[12px] text-[#78716C]">Charcoal: progress · Stone: health score</p>
              </div>
              <div className="h-[220px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={deptChartData} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E7E5E4" vertical={false} />
                    <XAxis dataKey="department" tick={{ fill: "#57534E", fontSize: 12 }} axisLine={false} tickLine={false} />
                    <YAxis domain={[0, 100]} tick={{ fill: "#78716C", fontSize: 11 }} axisLine={false} tickLine={false} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#FFFFFF",
                        border: "1px solid #E7E5E4",
                        borderRadius: "8px",
                        fontSize: "12px",
                      }}
                    />
                    <Bar dataKey="progress" fill="#1C1917" radius={[4, 4, 0, 0]} maxBarSize={32} />
                    <Bar dataKey="health" fill="#A8A29E" radius={[4, 4, 0, 0]} maxBarSize={32} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </section>

          {/* Process Debt & Manager Load */}
          <section className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <div className="rw-card space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-[15px] font-semibold text-[#1C1917]">Process Debt Alerts</h2>
                <span className="rw-badge rw-badge-warning rw-tabular">
                  {overview.process_debt.length} repeated
                </span>
              </div>
              <p className="text-[12px] text-[#78716C]">
                Tasks delayed or pending across 2+ joiners — signals systemic bottlenecks.
              </p>
              {overview.process_debt.length === 0 ? (
                <p className="text-[13px] text-[#78716C]">No repeat bottlenecks detected.</p>
              ) : (
                <ul className="divide-y divide-[#E7E5E4]">
                  {overview.process_debt.map((d) => {
                    const joinerNameById = new Map(
                      overview.joiners.map((j) => [j.employee.id, j.employee.name])
                    );
                    const affectedNames = d.affected_employee_ids
                      .map((id) => joinerNameById.get(id) ?? id)
                      .join(", ");
                    const ownerLabel = formatLabel(d.owner_type);
                    return (
                      <li key={d.task_key} className="flex items-center justify-between py-2.5 text-[13px]">
                        <div>
                          <div className="font-medium text-[#1C1917]">{d.title}</div>
                          <div className="text-[11.5px] text-[#78716C]">
                            Owner: {ownerLabel} · {affectedNames}
                          </div>
                        </div>
                        <span className="rw-badge rw-badge-warning rw-tabular">
                          <AlertTriangle className="h-3 w-3" />
                          {d.affected_joiner_count} joiners
                        </span>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>

            <div className="rw-card !p-0 overflow-hidden">
              <div className="border-b border-[#E7E5E4] px-6 pt-6 pb-4">
                <h2 className="text-[15px] font-semibold text-[#1C1917]">Manager Load</h2>
              </div>
              <table className="w-full text-left text-[13px]">
                <thead className="border-b border-[#E7E5E4] bg-[#FAFAF9] text-[11.5px] font-medium text-[#78716C]">
                  <tr>
                    <th className="px-6 py-2.5">Manager</th>
                    <th className="px-3 py-2.5">Joiners</th>
                    <th className="px-3 py-2.5">Overdue</th>
                    <th className="px-6 py-2.5 text-right">Digest</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E7E5E4]">
                  {overview.manager_load.map((m) => (
                    <tr key={m.manager_id}>
                      <td className="px-6 py-3">
                        <div className="font-medium text-[#1C1917]">{m.manager_name}</div>
                        <div className="text-[11.5px] text-[#78716C]">{m.department}</div>
                      </td>
                      <td className="px-3 py-3 rw-tabular text-[#57534E]">{m.active_joiners}</td>
                      <td className="px-3 py-3 rw-tabular">
                        <span
                          className={
                            m.overdue_company_tasks > 0 ? "rw-badge rw-badge-warning" : "rw-badge"
                          }
                        >
                          {m.overdue_company_tasks}
                        </span>
                      </td>
                      <td className="px-6 py-3 text-right">
                        <button
                          type="button"
                          onClick={() => handleDigest(m.manager_id)}
                          disabled={busyId === `dig:${m.manager_id}`}
                          className="rw-btn-ghost py-1 text-[12px]"
                        >
                          <Mail className="h-3 w-3" />
                          {busyId === `dig:${m.manager_id}` ? "Drafting…" : "Bundle"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          {/* Full 5-Joiner Roster */}
          <section className="rw-card p-0 overflow-hidden">
            <div className="flex items-center justify-between border-b border-[#E7E5E4] px-6 py-4">
              <h2 className="text-[15px] font-semibold text-[#1C1917]">All New Joiners</h2>
              <span className="text-[12px] text-[#78716C] rw-tabular">
                Surveys: {overview.survey_summary.total_responses}
                {overview.survey_summary.avg_score !== null
                  ? ` (avg ${overview.survey_summary.avg_score}/5)`
                  : ""}
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-[13px]">
                <thead className="border-b border-[#E7E5E4] bg-[#FAFAF9] text-[11.5px] font-medium text-[#78716C]">
                  <tr>
                    <th className="px-6 py-3">Employee</th>
                    <th className="px-4 py-3">Entity / Manager</th>
                    <th className="px-4 py-3">Progress</th>
                    <th className="px-4 py-3">Health</th>
                    <th className="px-4 py-3">Access</th>
                    <th className="px-6 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E7E5E4]">
                  {overview.joiners.map((j) => {
                    const locked = j.metrics.sensitive_access_status === "LOCKED";
                    return (
                      <tr key={j.employee.id} className="hover:bg-[#FAFAF9]/60">
                        <td className="px-6 py-3.5">
                          <div className="font-medium text-[#1C1917]">{j.employee.name}</div>
                          <div className="text-[12px] text-[#78716C]">
                            {j.employee.designation} · {j.employee.department}
                          </div>
                        </td>
                        <td className="px-4 py-3.5 text-[#57534E]">
                          <div>{j.employee.entity}</div>
                          <div className="text-[11.5px] text-[#78716C]">{j.manager_name || "—"}</div>
                        </td>
                        <td className="px-4 py-3.5 rw-tabular">
                          <div className="font-medium text-[#1C1917]">
                            {j.metrics.overall_progress_pct}%
                          </div>
                          <div className="text-[11px] text-[#78716C]">
                            J {j.metrics.joiner_output_pct}% / C {j.metrics.company_delivery_pct}%
                          </div>
                        </td>
                        <td className="px-4 py-3.5 rw-tabular">
                          <span
                            className={
                              j.metrics.health_score < 55
                                ? "rw-badge rw-badge-danger"
                                : j.metrics.health_score < 80
                                  ? "rw-badge rw-badge-warning"
                                  : "rw-badge rw-badge-success"
                            }
                          >
                            {j.metrics.health_score}
                          </span>
                        </td>
                        <td className="px-4 py-3.5">
                          <span className={locked ? "rw-badge rw-badge-danger" : "rw-badge rw-badge-success"}>
                            {locked ? <Lock className="h-3 w-3" /> : <Unlock className="h-3 w-3" />}
                            {j.metrics.sensitive_access_status}
                          </span>
                        </td>
                        <td className="px-6 py-3.5 text-right">
                          <div className="inline-flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() => handleRunReview(j.employee.id)}
                              disabled={busyId === `rev:${j.employee.id}`}
                              className="rw-btn-ghost py-1 text-[12px]"
                            >
                              {busyId === `rev:${j.employee.id}` ? "Running…" : "AI Review"}
                            </button>
                            <button
                              type="button"
                              onClick={() => openNotionModal(j.employee.id, j.employee.name)}
                              disabled={busyId === `notion:${j.employee.id}`}
                              className="rw-btn-ghost py-1 text-[12px]"
                            >
                              Notion Brief
                            </button>
                            <button
                              type="button"
                              onClick={() => handleNudgeJoiner(j.employee.id, j.employee.name)}
                              disabled={busyId === `nudge:${j.employee.id}`}
                              className="rw-btn-ghost py-1 text-[12px]"
                            >
                              {busyId === `nudge:${j.employee.id}` ? "Drafting…" : "Nudge Joiner"}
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

          {/* Inline Feedback Cards when actions run from Overview */}
          {(activeReview || activeDigest || activeNotion) && (
            <section className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              {activeReview && (
                <div className="rw-card space-y-2">
                  <div className="flex items-center justify-between">
                    <h3 className="text-[14px] font-semibold text-[#1C1917]">
                      Latest AI Review (Queued #{activeReview.action_id})
                    </h3>
                    <span className="rw-badge">{activeReview.mode}</span>
                  </div>
                  <p className="text-[13px] text-[#57534E]">{activeReview.executive_summary}</p>
                  <button
                    type="button"
                    onClick={() => setTab("queue")}
                    className="rw-btn-ghost py-1 text-[12px]"
                  >
                    Open Action Queue
                  </button>
                </div>
              )}
              {activeDigest && (
                <div className="rw-card space-y-2">
                  <div className="flex items-center justify-between">
                    <h3 className="text-[14px] font-semibold text-[#1C1917]">
                      Bundled Digest (#{activeDigest.action_id})
                    </h3>
                    <span className="rw-badge rw-badge-accent">
                      {activeDigest.email_count} email
                    </span>
                  </div>
                  <p className="text-[13px] text-[#57534E]">
                    {activeDigest.draft_email.subject}
                  </p>
                  <button
                    type="button"
                    onClick={() => setTab("queue")}
                    className="rw-btn-ghost py-1 text-[12px]"
                  >
                    Review in Queue
                  </button>
                </div>
              )}
              {activeNotion && (
                <div className="rw-card space-y-2 lg:col-span-2">
                  <div className="flex items-center justify-between">
                    <h3 className="text-[14px] font-semibold text-[#1C1917]">
                      {activeNotion.title}
                    </h3>
                    <span className="rw-badge rw-badge-warning">
                      Notion: {activeNotion.status}
                    </span>
                  </div>
                  <p className="text-[12.5px] text-[#78716C] rw-tabular">
                    {activeNotion.preview_blocks.length} structured blocks generated.
                  </p>
                </div>
              )}
            </section>
          )}
        </div>
      )}

      {/* === TAB: ACTION QUEUE === */}
      {tab === "queue" && (
        <section className="space-y-4">
          {queueError && (
            <div className="flex items-start justify-between gap-3 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-[12.5px] font-medium text-[#991B1B]">
              <div className="flex items-start gap-2">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                <span>{queueError}</span>
              </div>
              <button
                type="button"
                onClick={() => setQueueError(null)}
                className="shrink-0 text-[#991B1B] hover:opacity-75"
                aria-label="Dismiss error banner"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          )}
          {queue.length === 0 ? (
            <div className="rw-card text-[13px] text-[#78716C]">
              Action Queue is empty. Run an AI Review or Bundled Digest from Overview to queue a draft for human approval.
            </div>
          ) : (
            queue.map((item) => (
              <div key={item.id} className="rw-card space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[14px] font-semibold text-[#1C1917]">
                        {item.subject}
                      </span>
                      {item.action_type === "negative_survey_hr_review" && (
                        <span className="rw-badge">Confidential HR Review</span>
                      )}
                      <span
                        className={
                          item.priority === "critical"
                            ? "rw-badge rw-badge-danger"
                            : "rw-badge rw-badge-warning"
                        }
                      >
                        {item.priority}
                      </span>
                      <span
                        className={
                          item.status === "approved"
                            ? "rw-badge rw-badge-success"
                            : item.status === "failed"
                              ? "rw-badge rw-badge-danger"
                              : item.status === "dismissed"
                                ? "rw-badge"
                                : "rw-badge rw-badge-accent"
                        }
                      >
                        {item.status.replace("_", " ")}
                      </span>
                    </div>
                    <p className="text-[12px] text-[#78716C] rw-tabular">
                      To: {item.target_owner_name || item.target_owner_id} (
                      {item.target_owner_email || "—"}) · Bundled:{" "}
                      {item.bundled_employee_ids
                        .map(
                          (id) =>
                            allUsers.find((u) => u.id === id)?.name ??
                            overview?.joiners.find((j) => j.employee.id === id)?.employee.name ??
                            id
                        )
                        .join(", ")}{" "}
                      · {formatIST(item.created_at)}
                    </p>
                  </div>

                  {(item.status === "pending_approval" || item.status === "failed") && (
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => handleApprove(item.id)}
                        disabled={busyId === `app:${item.id}`}
                        className="rw-btn-primary"
                      >
                        {item.status === "failed" ? (
                          <RefreshCw className="h-3.5 w-3.5" />
                        ) : (
                          <Check className="h-3.5 w-3.5" />
                        )}
                        {busyId === `app:${item.id}`
                          ? "Sending…"
                          : item.status === "failed"
                            ? "Retry Send"
                            : "Approve & Send (Email MCP)"}
                      </button>
                      <button
                        type="button"
                        onClick={() => handleDismiss(item.id)}
                        disabled={busyId === `dis:${item.id}`}
                        className="rw-btn-ghost"
                      >
                        <X className="h-3.5 w-3.5" />
                        Dismiss
                      </button>
                    </div>
                  )}
                </div>

                <pre className="whitespace-pre-wrap rounded-lg border border-[#E7E5E4] bg-[#FAFAF9] p-4 font-mono text-[12px] text-[#57534E]">
                  {item.draft_body}
                </pre>

                {item.status === "failed" && (item.error_message || item.outcome_note) && (
                  <div className="flex items-start gap-2 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2.5 text-[12px] text-[#991B1B]">
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                    <span>
                      Send failed: {item.error_message || item.outcome_note}
                    </span>
                  </div>
                )}

                {item.status !== "failed" && item.outcome_note && (
                  <p className="text-[12px] text-[#78716C]">Outcome: {item.outcome_note}</p>
                )}
              </div>
            ))
          )}
        </section>
      )}

      {/* === TAB: AUDIT & GOVERNANCE === */}
      {tab === "audit" && (
        <section className="rw-card p-0 overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E7E5E4] px-6 py-4">
            <div>
              <h2 className="text-[15px] font-semibold text-[#1C1917]">
                Immutable Audit Log (Append-Only)
              </h2>
              <p className="text-[12px] text-[#78716C]">
                Every task update, AI review, safety escalation, and MCP write is recorded.
              </p>
            </div>
            <span className="rw-badge rw-badge-success">
              <ShieldCheck className="h-3 w-3" />
              DPDP-Aligned Design (Demo)
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[12.5px]">
              <thead className="border-b border-[#E7E5E4] bg-[#FAFAF9] text-[11.5px] font-medium text-[#78716C]">
                <tr>
                  <th className="px-6 py-3">Timestamp</th>
                  <th className="px-4 py-3">Actor</th>
                  <th className="px-4 py-3">Role</th>
                  <th className="px-4 py-3">Action</th>
                  <th className="px-4 py-3">Target</th>
                  <th className="px-6 py-3">PII Masked</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E7E5E4]">
                {(() => {
                  const userNameById = new Map<string, string>();
                  for (const u of allUsers) {
                    userNameById.set(u.id, u.name);
                  }
                  if (overview) {
                    for (const j of overview.joiners) {
                      userNameById.set(j.employee.id, j.employee.name);
                    }
                  }
                  const formatActor = (actorId: string | null) => {
                    if (!actorId || actorId === "system") return "System";
                    return userNameById.get(actorId) ?? actorId;
                  };
                  const formatTarget = (targetType: string, targetId: string) => {
                    if (targetType === "system") return "System";
                    if (targetType === "action_queue" || targetType === "employee_task") {
                      return `${targetType}:#${targetId}`;
                    }
                    const resolved = userNameById.get(targetId);
                    if (resolved) return `${targetType}:${resolved}`;
                    return `${targetType}:${targetId}`;
                  };
                  return auditLogs.map((log) => (
                    <tr key={log.id}>
                      <td className="px-6 py-3 rw-tabular text-[#57534E] whitespace-nowrap">
                        {formatIST(log.created_at)}
                      </td>
                      <td className="px-4 py-3 text-[12px] font-medium text-[#1C1917]">
                        {formatActor(log.actor_id)}
                      </td>
                      <td className="px-4 py-3 text-[#57534E]">
                        {formatLabel(log.actor_role)}
                      </td>
                      <td className="px-4 py-3 font-medium text-[#1C1917]">{log.action}</td>
                      <td className="px-4 py-3 font-mono text-[11.5px] text-[#57534E]">
                        {formatTarget(log.target_type, log.target_id)}
                      </td>
                      <td className="px-6 py-3">
                        <span className={log.pii_masked ? "rw-badge rw-badge-success" : "rw-badge"}>
                          {log.pii_masked ? "Masked" : "N/A"}
                        </span>
                      </td>
                    </tr>
                  ));
                })()}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* === TAB: POLICY DOCS === */}
      {tab === "policies" && (
        <div className="space-y-6">
          <section className="rw-card !p-0 overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E7E5E4] px-6 pt-6 pb-4">
              <div>
                <h2 className="text-[15px] font-semibold text-[#1C1917]">
                  Policy Knowledge Base
                </h2>
                <p className="text-[12px] text-[#78716C]">
                  Active company policies used by Rampway Copilot for answers and guidance.
                </p>
              </div>
              <span className="rw-badge rw-tabular">{policies.length} PDFs</span>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-[12.5px]">
                <thead className="border-b border-[#E7E5E4] bg-[#FAFAF9] text-[11.5px] font-medium text-[#78716C]">
                  <tr>
                    <th className="px-6 py-3">Filename</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3">Size</th>
                    <th className="px-6 py-3">Updated (IST)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E7E5E4]">
                  {policies.map((doc) => (
                    <tr key={doc.source_file}>
                      <td className="px-6 py-3 font-mono text-[12px] font-medium text-[#1C1917]">
                        {doc.source_file}
                      </td>
                      <td className="px-4 py-3">
                        <span className="rw-badge rw-badge-success">Active</span>
                      </td>
                      <td className="px-4 py-3 rw-tabular text-[#78716C]">
                        {doc.size_bytes > 0 ? `${(doc.size_bytes / 1024).toFixed(1)} KB` : "—"}
                      </td>
                      <td className="px-6 py-3 rw-tabular text-[#57534E] whitespace-nowrap">
                        {doc.updated_at ? formatIST(doc.updated_at) : "—"}
                      </td>
                    </tr>
                  ))}
                  {policies.length === 0 && (
                    <tr>
                      <td colSpan={4} className="px-6 py-6 text-center text-[#78716C]">
                        No policy PDFs indexed yet.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>

          <section className="rw-card max-w-2xl space-y-4">
            <div>
              <h3 className="text-[14px] font-semibold text-[#1C1917]">Upload or Replace Policy PDF</h3>
              <p className="text-[12px] text-[#78716C]">
                PDF only (max 10 MB, readable text required). Replacing a document immediately updates Copilot to use the latest version.
              </p>
            </div>

            <form onSubmit={handleUploadPolicy} className="space-y-4">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <label className="flex flex-col gap-1 text-[12px] font-medium text-[#57534E]">
                  <span>Action</span>
                  <select
                    value={policyReplaceTarget}
                    onChange={(e) => setPolicyReplaceTarget(e.target.value)}
                    className="rw-input w-full"
                  >
                    <option value="">Add as new policy</option>
                    {policies.map((doc) => (
                      <option key={doc.source_file} value={doc.source_file}>
                        Replace: {doc.source_file}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="flex flex-col gap-1 text-[12px] font-medium text-[#57534E]">
                  <span>Policy PDF</span>
                  <input
                    key={policyInputKey}
                    type="file"
                    accept=".pdf,application/pdf"
                    onChange={(e) => {
                      setPolicyFile(e.target.files?.[0] ?? null);
                      setPolicyFeedback(null);
                    }}
                    className="rw-input w-full py-1.5 text-[12px]"
                  />
                </label>
              </div>

              {policyFeedback && (
                <div
                  className={
                    policyFeedback.kind === "success"
                      ? "rounded-lg border border-[#D9F99D] bg-[#F7FEE7] px-4 py-2.5 text-[12.5px] font-medium text-[#3F6212]"
                      : "rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-2.5 text-[12.5px] font-medium text-[#991B1B]"
                  }
                >
                  {policyFeedback.text}
                </div>
              )}

              <button
                type="submit"
                disabled={uploadingPolicy || !policyFile}
                className="rw-btn-primary"
              >
                <Upload className="h-3.5 w-3.5" />
                {uploadingPolicy ? "Updating Policy…" : "Upload & Update Policy"}
              </button>
            </form>
          </section>
        </div>
      )}

      {/* === TAB: MCP HUB === */}
      {tab === "mcp" && (
        <div className="space-y-6">
          <section className="rw-card !p-0 overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E7E5E4] px-6 pt-6 pb-4">
              <div>
                <h2 className="text-[15px] font-semibold text-[#1C1917]">
                  Live Discovered MCP Tools
                </h2>
                <p className="text-[12px] text-[#78716C]">
                  Discovered live from{" "}
                  <span className="font-mono text-[#57534E]">
                    {mcpTools?.server || "rampway-mcp"}
                  </span>{" "}
                  via official Python MCP{" "}
                  <span className="font-mono text-[#57534E]">ClientSession</span>.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="rw-badge font-mono">
                  protocol: {mcpTools?.protocol || "mcp"}
                </span>
                <span className="rw-badge font-mono">
                  transport: {mcpTools?.transport || "stdio"}
                </span>
                <span className="rw-badge rw-badge-success rw-tabular">
                  {mcpTools?.tools.length ?? 0} tools
                </span>
              </div>
            </div>

            {mcpTools?.error ? (
              <div className="px-6 py-4">
                <div className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-2.5 text-[12.5px] font-medium text-[#991B1B]">
                  Tool discovery error: {mcpTools.error}
                </div>
              </div>
            ) : (
              <div className="divide-y divide-[#E7E5E4]">
                {(mcpTools?.tools ?? []).map((tool) => (
                  <div
                    key={tool.name}
                    className="flex flex-col gap-2 px-6 py-4 sm:flex-row sm:items-start sm:justify-between"
                  >
                    <div className="space-y-1">
                      <div className="font-mono text-[13px] font-semibold text-[#1C1917]">
                        {tool.name}
                      </div>
                      <p className="max-w-2xl text-[12.5px] text-[#57534E]">
                        {tool.description.split("\n")[0]}
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-1.5 sm:justify-end">
                      {tool.input_keys.map((key) => (
                        <span
                          key={key}
                          className="rounded border border-[#E7E5E4] bg-[#FAFAF9] px-2 py-0.5 font-mono text-[11px] text-[#57534E]"
                        >
                          {key}
                        </span>
                      ))}
                    </div>
                  </div>
                ))}
                {(!mcpTools || mcpTools.tools.length === 0) && (
                  <div className="px-6 py-6 text-center text-[12.5px] text-[#78716C]">
                    No MCP tools discovered yet.
                  </div>
                )}
              </div>
            )}
          </section>

          <section className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {connectors.map((c) => {
              const Icon = CONNECTOR_ICONS[c.connector] || GitBranch;
              const badgeClass =
                c.mode === "live"
                  ? "rw-badge rw-badge-success"
                  : c.mode === "simulated"
                    ? "rw-badge rw-badge-warning"
                    : "rw-badge";
              const modeLabel =
                c.mode === "plugin_ready" ? "Plugin Ready" : c.mode;
              return (
                <div key={c.connector} className="rw-card space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2.5">
                      <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-[#E7E5E4] bg-[#FAFAF9]">
                        <Icon className="h-4 w-4 text-[#1C1917]" />
                      </div>
                      <div>
                        <div className="text-[14px] font-semibold text-[#1C1917]">
                          {formatLabel(c.connector)}
                        </div>
                        <div className="text-[11px] font-mono text-[#78716C]">
                          {c.access}
                          {c.transport ? ` · ${c.transport}` : ""}
                        </div>
                      </div>
                    </div>
                    <span className={badgeClass}>{modeLabel}</span>
                  </div>
                  <p className="text-[12.5px] text-[#57534E]">{c.description}</p>
                </div>
              );
            })}
          </section>
        </div>
      )}

      {/* === TAB: JOURNEY BUILDER === */}
      {tab === "builder" && (
        <section className="rw-card max-w-2xl space-y-4">
          <div>
            <h2 className="text-[16px] font-semibold text-[#1C1917]">
              Live Journey Builder
            </h2>
            <p className="text-[12.5px] text-[#78716C]">
              Add a new task template and automatically assign it to matching joiners in real time.
            </p>
          </div>
          <form onSubmit={handleCreateTemplate} className="space-y-4">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <label className="flex flex-col gap-1 text-[12px] font-medium text-[#57534E]">
                <span>Task Key (snake_case)</span>
                <input
                  required
                  value={taskKey}
                  onChange={(e) => setTaskKey(e.target.value)}
                  className="rw-input w-full font-mono"
                />
              </label>
              <label className="flex flex-col gap-1 text-[12px] font-medium text-[#57534E]">
                <span>Target Role</span>
                <select
                  required
                  value={targetRole}
                  onChange={(e) => handleTargetRoleChange(e.target.value)}
                  className="rw-input w-full"
                >
                  {Object.entries(ROLE_PRESETS).map(([value, preset]) => (
                    <option key={value} value={value}>
                      {preset.label}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            <label className="block space-y-1 text-[12px] font-medium text-[#57534E]">
              <span>Title</span>
              <input
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className="rw-input w-full"
              />
            </label>

            <label className="block space-y-1 text-[12px] font-medium text-[#57534E]">
              <span>Description</span>
              <textarea
                required
                rows={2}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                className="rw-input w-full resize-none"
              />
            </label>

            <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
              <label className="space-y-1 text-[12px] font-medium text-[#57534E]">
                <span>Phase</span>
                <select
                  value={phase}
                  onChange={(e) => setPhase(e.target.value as Phase)}
                  className="rw-input w-full"
                >
                  <option value="pre_joining">Pre-Joining</option>
                  <option value="onboarding">Day 1–30</option>
                  <option value="post_onboarding">Day 30–90</option>
                </select>
              </label>
              <label className="space-y-1 text-[12px] font-medium text-[#57534E]">
                <span>Pillar</span>
                <select
                  value={pillar}
                  onChange={(e) => setPillar(e.target.value as Pillar)}
                  className="rw-input w-full"
                >
                  <option value="understand">Understand</option>
                  <option value="connect">Connect</option>
                  <option value="build">Build</option>
                  <option value="contribute">Contribute</option>
                </select>
              </label>
              <label className="space-y-1 text-[12px] font-medium text-[#57534E]">
                <span>Owner</span>
                <select
                  value={ownerType}
                  onChange={(e) => setOwnerType(e.target.value as OwnerType)}
                  className="rw-input w-full"
                >
                  <option value="joiner">Joiner</option>
                  <option value="manager">Manager</option>
                  <option value="hr">HR</option>
                  <option value="it">IT</option>
                </select>
              </label>
              <label className="space-y-1 text-[12px] font-medium text-[#57534E]">
                <span>SLA Days</span>
                <input
                  type="number"
                  value={slaDays}
                  onChange={(e) => setSlaDays(Number(e.target.value))}
                  className="rw-input w-full rw-tabular"
                />
              </label>
            </div>

            <div className="flex flex-wrap items-center gap-6">
              <label className="flex flex-col gap-1 text-[12px] font-medium text-[#57534E]">
                <span>Timeline Label</span>
                <input
                  value={timelineLabel}
                  onChange={(e) => setTimelineLabel(e.target.value)}
                  className="rw-input w-40"
                />
              </label>
              <label className="flex items-center gap-2 pt-4 text-[13px] text-[#57534E]">
                <input
                  type="checkbox"
                  checked={isCompliance}
                  onChange={(e) => setIsCompliance(e.target.checked)}
                />
                Compliance Lock Task
              </label>
              <label className="flex items-center gap-2 pt-4 text-[13px] text-[#57534E]">
                <input
                  type="checkbox"
                  checked={isFirstWin}
                  onChange={(e) => setIsFirstWin(e.target.checked)}
                />
                First Real Win
              </label>
            </div>

            <button type="submit" disabled={creatingTpl} className="rw-btn-primary">
              <Plus className="h-3.5 w-3.5" />
              {creatingTpl ? "Assigning…" : "Add & Auto-Assign Task"}
            </button>
          </form>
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
                disabled={busyId === `notion:${notionTarget.id}`}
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
                disabled={busyId === `notion:${notionTarget.id}`}
                className="rw-btn-ghost"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleNotionSync}
                disabled={busyId === `notion:${notionTarget.id}`}
                className="rw-btn-primary"
              >
                {busyId === `notion:${notionTarget.id}` ? "Syncing…" : "Sync to Notion"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

