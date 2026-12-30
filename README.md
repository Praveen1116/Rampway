# Rampway

Execution-first, AI-native 90-day onboarding platform built for AceVector's group ecosystem (`Snapdeal`, `Unicommerce / Shipway`, `Stellaro / Rangita`).

Most onboarding tools are static checkbox trackers or chat wrappers around HR FAQs. Rampway treats onboarding as a **two-sided execution system**: it measures **Joiner Output** separately from **Company Delivery** (manager, HR, and IT responsibilities) so a new joiner is never penalized for an overdue manager check-in, delayed IT setup, or missing orientation session.

---

## Live Cloud Deployment

- **Frontend (Vercel):** https://rampway-xi.vercel.app
- **Backend (Azure Container Apps, East Asia, `rg-Rampway`):** https://rampway-backend.jollyisland-e3d6527f.eastasia.azurecontainerapps.io
- **Runtime:** Embedded Qdrant inside the container (all 5 policy PDFs auto-indexed on startup via `backend/entrypoint.sh`; no external Qdrant Cloud required in production). SQLite runs ephemerally at `/app/data/rampway.db` with `min/max replicas = 1`; trigger an **Azure Revision Restart** for a clean demo reset.
- **Live LLM fallback order:** `groq_live` → `fallback_live` (Microsoft Foundry `gpt-4.1-mini` OpenAI-compatible v1 endpoint, used in East Asia because Groq and Gemini geo-block Hong Kong egress IPs) → `offline_fallback`.
- **Live-verified MCP tools (`stdio`):** `upsert_notion_brief`, `send_approved_email` (Resend with `DEMO_EMAIL_OVERRIDE`), and `search_policy_docs`.

---

## 1. What's Inside (Core Features)

- **Three RBAC-scoped views on one shared SQLite dataset (`./backend/rampway.db`):**
  - **New Joiner View:** Dynamic entity welcome (`Your first friends at {entity}`), Two-Sided Execution Score, Time-to-First-Win, Sensitive Access lock status, company-blocker banner, multi-entity context bridge, pillar-filtered 90-day journey (joiner-owned tasks editable; `POSH & PII Training` locked behind proof quiz), Day-30/90 experience surveys, recent activity (latest 5, IST, internal notes hidden), and `My Data (DSAR)` JSON export.
  - **Hiring Manager View:** Direct-report cohort table with Two-Sided Score, sensitive access status, Time-to-First-Win, priority-sorted inline `Tasks & Feedback` editor (Overdue → In Progress → Not Started → Completed, prerequisite-locked `409`), uniformly redacted `Experience Surveys` card (`"Submitted (HR-confidential)"` for all surveys 1–5, no score/comment/risk-penalty inference), per-joiner `Recent Activity` (includes internal `manual_note` entries), `Run AI Review`, `Sync Brief to Notion` (optional note modal), and `Nudge Joiner`.
  - **HR Team View (6 tabs):**
    - **Overview:** Recharts phase & department completion charts, Process Debt alerts, Manager Load table with bundled digest trigger, `+ Add Joiner` modal, and clickable `All New Joiners` roster (opens centered task modal to manage HR/IT/Manager tasks without bypassing `POSH`).
    - **Action Queue:** Filter strip with live counts (`Pending` default | `Failed` | `Approved` | `Dismissed`), compact collapsible cards, `Demo Date` clock toolbar (`Run Sweep`, `Simulate +2 days`, `Reset Date`), human-in-the-loop `Approve & Send (Email MCP)` / `Retry Send` / `Dismiss`.
    - **Audit & Governance:** Immutable append-only audit trail in IST (`Asia/Kolkata`).
    - **Policy Docs:** HR-only Knowledge Base (`Status: Active`, `"Upload & Update Policy"`) + collapsible **`POSH Proof Quiz (HR Controlled)`** generator, editor, and publisher.
    - **MCP Hub:** Live discovered `stdio` MCP tools from `rampway-mcp` plus connector statuses (`notion` & `email` live/simulated; `hrms`, `lms`, `calendar`, `github` = `Plugin Ready`).
    - **Journey Builder:** Live role-targeted task template injection with presets for all 5 seeded designations plus `all`.
- **Exact 22 LaUnChpad tasks + 5 role-specific First Real Win tasks (27 templates)** across 3 phases (`pre_joining`, `onboarding` Day 1–30, `post_onboarding` Day 30–90) and 4 outcome pillars (*Understand*, *Connect*, *Build*, *Contribute*), linked by `depends_on_key` dependency chains.
- **Deterministic scoring engine (`backend/scoring.py`):** Computes `overall_progress_pct`, `joiner_output_pct`, `company_delivery_pct`, `health_score` (0–100) with `risk_signals`, `critical_path_blockers`, `days_to_first_win`, `preflight_status` (`READY` / `AT_RISK`), `sensitive_access_status` (`LOCKED` until `POSH` proof quiz passes), `manager_load`, and `process_debt` (tasks delayed or active across 2+ joiners). Uses `get_demo_today(db)` consistently.
- **HR-Only "Add New Joiner" Flow (`POST /api/hr/joiners/draft-tasks`, `POST /api/hr/joiners`):** Supports **any free-text role** (e.g., `SDE`, `Intern`, `Product Manager`, `Sales Executive`, `TA`, `Manager`). Always attaches the **22 base LaUnChpad tasks** deterministically (starting with `sensitive_access_status = "LOCKED"`), drafts **3 role-specific tasks** via the LLM fallback chain for HR review/edit/approve (with `role_type="joiner"` enforced — no privilege escalation even if role title is `"Manager"`), assigns `current_phase="pre_joining"` when `joining_date` is in the future (vs `"onboarding"` for today/past dates), and immediately refreshes the `Viewing as` switcher and all 3 views. Note: all 5 seeded joiners reflect the PDF's 35%–90% Day 1–90 scenarios, so `Pre-Joining` starts 100% done until a future-dated joiner is added.
- **HR-Owned POSH & PII Proof Quiz (`backend/models.py`, `backend/ai_routes.py`):** Only HR can generate, edit, and approve/publish the quiz from the active POSH policy PDF (`3 MCQ + 1 short_exact`). Graded **100% deterministically in Python** (answer keys never exposed to clients). Manual `PATCH` completion of `POSH & PII Training` returns **`409 Conflict`** for all roles. Passing (`>= 3/4`) auto-completes `POSH` and unlocks sensitive access; `>= 2` failed attempts create/update **1** deduped `critical` `pending_approval` HR support draft (`posh_quiz_support_hr`). Centered 16:9-proportioned modal in Joiner View; auto-collapsing active quiz summary in HR `Policy Docs`.
- **Root-Cause Overdue Sweep & Demo Clock (`backend/demo_clock.py`, `backend/ai_routes.py`):** Persistent `app_state` clock offset (`GET /api/hr/demo-clock`, `POST /api/hr/demo-clock/advance`, `POST /api/hr/demo-clock/reset`) + `POST /api/hr/sweep`. Targets **only** incomplete, unblocked/root-cause tasks overdue by `>= 2d` (normal) or `>= 1d` (compliance) — never future-phase or blocked tasks. Bundles at most **1** `pending_approval` reminder per `recipient_email` (deduped in place) with deterministic `priority` (`critical` / `high` / `normal`). Advancing `demo_now` by `+2 days` auto-escalates unresolved reminders into **1** deduped `critical` HR draft (`overdue_escalation_hr`).
- **Parallel Workflow AI Review (`backend/agents.py`):** Built on Microsoft Agent Framework (`agent-framework-core`) `WorkflowBuilder` Fan-Out / Fan-In — **Parallel workflow: 4 specialist executors (3 deterministic + 1 Hybrid RAG retriever) feeding 1 LLM synthesis agent**:
  - 4 parallel executors: `dependency_load_agent`, `compliance_agent`, `survey_signal_agent`, `policy_rag_agent`.
  - 1 fan-in executor: `synthesis_action_agent` (strict JSON schema, deterministic priority override, `"due today"` wording when `0d` overdue, plain-text email sanitizer).
  - **Idempotent Action Queue deduplication:** Re-running `AI Review`, `Nudge Joiner`, `Bundled Manager Digest`, or sweeps updates the existing `pending_approval` row in place instead of creating duplicates.
- **Strict Manager Survey Blindness & Negative Survey Escalation:**
  - For Hiring Managers, **all** submitted surveys (scores 1–5, not just `score <= 2`) are uniformly redacted as `"Submitted (HR-confidential)"` across `/api/employees`, dashboards, events (`importance` normalized to `"medium"`), `AI Review` (`surveys={n} (HR-confidential)`, no `negative=1`, no listening check-in action), `Bundled Digest`, `Nudge Joiner`, Copilot live snapshots, and **shared Notion Living Briefs** (even when HR triggers the sync). Scoring runs with `include_survey_penalty=False` for manager-safe views so `-20` health drops and `(+20 risk)` signals cannot reveal negative feedback.
  - Submitting a `score <= 2` survey automatically queues/updates **1** confidential `critical` `pending_approval` draft (`negative_survey_hr_review`) addressed to HR (never auto-sent). HR retains the full score, raw comment, `-20` risk signal, and escalation card; Joiners see their own submitted survey normally.
- **Rampway Copilot (`POST /api/ai/copilot`):** Live role-scoped data + 5 policy PDFs (Hybrid RAG). Features `build_copilot_live_context()` (strictly RBAC-scoped snapshot including grouped plain-English **`TODAY'S ACTIVITY`** in IST — matching both real today and `demo_now`, with `"No recorded actions yet today."` when empty), UI navigation directions, zero-LLM greeting/thanks responses, hard POSH safety escalation, 2-layer zero-Groq prompt-injection guard, reversible PII masking (`mask_pii()` / `unmask_pii()` including bare `PERSON_N` tokens), `View Masked Prompt` inspector, and per-user daily `localStorage` persistence (`rampway_copilot_${userId}_${istDate}`).
- **DueNotifications & TodaysFocusCard:** Header Bell popover listing exact actionable counts (for HR: `pending_approval` Action Queue rows + overdue HR tasks), live **`Mark Done`** buttons for both HR and Manager (respecting `409` dependency and `POSH` locks), in-memory dismissible due toast (`dismissedToastUsers`), and top-3 unblocked `TodaysFocusCard` with nonce-guarded `"Plan with Copilot"`.
- **Policy Docs Upload/Replace (`GET /api/hr/policies`, `POST /api/hr/policies/upload`):** HR-only Knowledge Base (`.pdf`, max 10 MB, readable text required). Validates, chunks, and embeds the new PDF *before* removing old Qdrant points for the target/replaced filename, and logs `policy_pdf_added` / `policy_pdf_updated`.
- **Real `stdio` MCP Server & Client (`backend/mcp_server.py`, `backend/mcp_clients.py`):** Built with the official Python `mcp` SDK (`FastMCP("rampway-mcp")` + `ClientSession` over `stdio`, stderr-only logging). Exposes 3 live-verified typed tools:
  - `upsert_notion_brief` — idempotent Notion child-page upsert preserving HR/manager `manual_note` entries (`approved=True` enforced inside the tool). Always writes manager-safe metrics and neutral `"Submitted (HR-confidential)"` survey entries to the shared Notion page.
  - `send_approved_email` — Resend HTTPS API / stdlib SMTP sender honoring `DEMO_EMAIL_OVERRIDE` (`approved=True` enforced inside the tool). On live error, returns explicit `status: "error"`, sets `action_queue.status = "failed"` with secret-redacted `error_message` (never fakes `"approved"`), logs `action_send_failed`, and offers **`Retry Send`**.
  - `search_policy_docs` — read-only wrapper around Qdrant Hybrid RAG.
  - `hrms`, `lms`, `calendar`, `github` stay registered as `plugin_ready` future adapters.

---

## 2. Architecture

```mermaid
flowchart LR
    UI["React + Vite Frontend (localhost:5173)"] -->|"x-demo-user-id + JSON"| API["FastAPI Backend (backend/main.py)"]

    API --> DB["SQLite (SQLAlchemy 2.x)"]
    API --> CLOCK["Demo Clock (backend/demo_clock.py)"]
    API --> SCORE["Deterministic Scoring Engine (backend/scoring.py)"]
    API --> GUARD["Safety & 2-Layer Injection Guard (ai_routes.py)"]

    GUARD -->|"safe query"| RAG["Qdrant Hybrid RAG (dense + BM25 + RRF)"]
    RAG -->|"server_hnsw or local_fallback"| DOCS["Policy PDFs (docs/)"]

    API --> AGENTS["Parallel Workflow: 4 Executors -> 1 LLM (backend/agents.py)"]
    AGENTS --> SCORE
    AGENTS --> RAG

    AGENTS --> PII["PII Masker (backend/pii.py)"]
    GUARD --> PII
    PII --> LLM["Groq -> Optional Fallback LLM -> offline_fallback"]

    AGENTS -->|"draft only (deduped)"| AQ["Action Queue (pending_approval / failed)"]
    AQ -->|"HR Approve & Send"| MCPC["MCP ClientSession (backend/mcp_clients.py)"]
    MCPC -->|"JSON-RPC over stdio"| MCPS["FastMCP Server (backend/mcp_server.py)"]
    MCPS --> EXT["Notion API / Resend or SMTP / Qdrant RAG"]
    API -->|"Append-only"| AUDIT["audit_logs (IST)"]
```

### Deterministic Logic vs. LLM

- **Kept strictly in Python (zero LLM):** All progress percentages, Two-Sided Scores, `health_score`, `critical_path_blockers`, `process_debt`, `manager_load`, `sensitive_access_status` (`LOCKED`/`UNLOCKED`), Action Queue `priority` (`critical`/`high`/`normal`) & deduplication, prerequisite dependency locks (`409`), `POSH` quiz grading & manual-bypass block (`409`), root-cause overdue sweeps & escalations, negative survey redaction, RBAC (`401`/`403`), PII masking/unmasking, POSH safety bypass, 2-layer prompt-injection checks, Nudge Joiner drafts, live Copilot snapshots, and `approved=True` MCP guards.
- **Sent to LLM (only after `mask_pii()`):** Executive review synthesis & email prose in `synthesis_action_agent`, bundled digest prose, draft `POSH` quiz generation (validated in Python), draft 3 role-specific joiner tasks (normalized in Python), and grounded conversational answers in `/api/ai/copilot`.
- **Multi-provider fallback chain (`backend/llm.py`):** Primary Groq (`groq_live`) → optional OpenAI-compatible secondary LLM (`fallback_live`, via `FALLBACK_LLM_API_KEY`, `FALLBACK_LLM_BASE_URL`, `FALLBACK_LLM_MODEL`, with `json_schema` → `json_object` degrade and code-fence stripping) → deterministic `offline_fallback`. Empty/whitespace replies are rejected and logged (never accepted as valid live output); default `max_tokens=1024`.

---

## 3. Tech Stack

| Layer | Technology | Purpose |
| --- | --- | --- |
| Frontend | React 19, TypeScript, Vite 6, Tailwind CSS v4 | Role-scoped dashboards, Copilot drawer, Quiz/Joiner modals |
| Data Viz / Icons | Recharts 3, lucide-react | Monochrome phase/department charts, minimal UI icons |
| Backend API | FastAPI, Uvicorn, Pydantic v2, python-dotenv | Typed REST API, CORS, RBAC dependency, OpenAPI schema |
| Persistence | SQLAlchemy 2.x, SQLite (`backend/rampway.db`) | Shared relational state, `app_state`, quiz tables, append-only `audit_logs` |
| Hybrid RAG | Qdrant (`qdrant-client`), FastEmbed, `pypdf` | Dense (`all-MiniLM-L6-v2`, 384-dim) + sparse (`Qdrant/bm25`, IDF) fused via RRF |
| Workflow Orchestration | `agent-framework-core` (`WorkflowBuilder`) | Parallel workflow: 4 specialist executors → 1 LLM synthesis agent |
| LLM Gateway | `openai` SDK → Groq / OpenAI-compatible fallback | `openai/gpt-oss-20b` (fast) / `openai/gpt-oss-120b` (smart) + `offline_fallback` |
| MCP Integration | Official Python `mcp` SDK (`FastMCP` + `ClientSession`) | `stdio` JSON-RPC server/client for Notion, Resend/SMTP, and policy search |

---

## 4. Security, Privacy & Guardrails

- **Server-side RBAC (`401`/`403`):** Every `/api/*` endpoint except `/health` and `/api/demo-users` resolves `x-demo-user-id` (including `GET /api/mcp/status`, while `GET /api/mcp/tools` is **HR only** to prevent unauthenticated subprocess spawning). Joiners cannot read another joiner's data or update non-`joiner` tasks (`403`). Managers cannot access non-direct reports, export DSAR data (`/my-data`, **`403`**), approve/dismiss `action_queue` items, or call `/api/hr/*` (`403`). `POST /api/posh-quiz/submit` is **Joiner only** (`403` for HR/managers; `409` if already passed).
- **Hard execution locks (`409 Conflict`):** Incomplete `depends_on_key` prerequisites block marking downstream tasks `completed` for **all roles**. Manual `PATCH` completion of `POSH & PII Training` is hard-blocked (`409`) for **all roles** — only passing the HR-approved proof quiz unlocks it.
- **Reversible PII masking (`backend/pii.py`):** `mask_pii()` masks emails, PANs, Aadhaar-like numbers, Indian phones, and `known_names` before every LLM call. `unmask_pii()` restores both bracketed (`[PERSON_1]`) and bare (`PERSON_1`) tokens locally using word boundaries.
- **Strict survey blindness & internal note privacy:** `manual_note` events are excluded from Joiner views, Copilot Joiner snapshots, and Mini-DSAR exports (`/my-data`, restricted to Self / HR only). For Hiring Managers, **all** surveys (1–5) are uniformly redacted as `"Submitted (HR-confidential)"` with `include_survey_penalty=False` across dashboards, `/api/employees`, events, AI Review (`surveys={n} (HR-confidential)`, no `negative=1`, no listening check-in), Bundled Digest, Nudge Joiner, Copilot, and shared Notion Living Briefs. HR retains full score, raw comment, `-20` risk, and the `negative_survey_hr_review` card.
- **Honest error handling & secret redaction:** Live Resend/SMTP/MCP failures transition Action Queue items to `failed` (never fake `approved`), strip API keys/tokens/tracebacks via `_sanitize_error_message()`, log `action_send_failed`, and allow `Retry Send`.
- **POSH safety bypass & 2-layer injection guard:** Harassment/POSH complaints skip the LLM and return official demo IC contacts immediately. Layer-1 regex (8 categories) + Layer-2 local FastEmbed cosine similarity (`0.70`) block prompt injections without calling Qdrant or Groq.
- **Human-in-the-loop MCP guard:** Both `mcp_server.py` tools and `mcp_clients.py` enforce `approved=True` (raising `PermissionError` otherwise).

---

## 5. Repository Structure

```text
Rampway/
├── .dockerignore                # Excludes .venv/, node_modules/, .env, *.db*, qdrant_storage/, .git/
├── .env.example                 # Environment variable placeholders (no secrets)
├── .gitignore                   # Ignores .venv/, node_modules/, .env, *.db*, dist/, qdrant_storage/
├── docker-compose.yml           # Local full-stack setup (qdrant:6334, backend:8000, frontend:3000)
├── README.md
├── backend/
│   ├── __init__.py
│   ├── Dockerfile               # Python 3.12-slim backend image (context: repo root)
│   ├── entrypoint.sh            # Seeds SQLite if missing + idempotent Qdrant auto-index + uvicorn
│   ├── main.py                  # FastAPI app, CORS_ORIGINS (localhost defaults), lifespan init_db(), GET /health
│   ├── db.py                    # SQLAlchemy engine, SessionLocal, additive SQLite migrations
│   ├── models.py                # ORM tables: employees, task_templates, employee_tasks, surveys,
│   │                            # activity_events, action_queue, audit_logs, app_state,
│   │                            # compliance_quizzes, compliance_quiz_attempts
│   ├── schemas.py               # Pydantic v2 request/response models
│   ├── demo_clock.py            # Persisted demo_now offset helpers
│   ├── seed.py                  # Idempotent seed (4 leaders, 5 joiners, 22+5 tasks, survey, events)
│   ├── scoring.py               # Pure-Python Two-Sided Score, health, blockers, manager_load, process_debt
│   ├── routes.py                # Core RBAC APIs, 409 guards, survey redaction/escalation, DSAR export
│   ├── pii.py                   # Reversible PII masker (bracketed + bare token unmasking)
│   ├── rag.py                   # Qdrant Hybrid RAG (dense + BM25 + RRF, upload/replace)
│   ├── llm.py                   # Groq -> fallback_live -> offline_fallback (+ empty-reply rejection)
│   ├── agents.py                # Parallel workflow (4 executors -> 1 LLM) + bundled digest
│   ├── mcp_server.py            # FastMCP("rampway-mcp") stdio server (3 typed tools, stderr logging)
│   ├── mcp_clients.py           # Real MCP ClientSession bridge over stdio + live tool discovery
│   ├── ai_routes.py             # AI review, digest, nudge, Copilot (+ live snapshot), Action Queue,
│   │                            # Demo Clock/Sweep, POSH quiz, Add Joiner, Notion, Policy upload, MCP
│   └── test_step2.py            # Isolated temp-DB verification suite
├── docs/                        # 5 sample demo policy PDFs (labeled Not Official AceVector Policy)
└── frontend/
    ├── Dockerfile               # Multi-stage node:22-alpine build -> nginx:alpine runtime
    ├── nginx.conf               # Serves dist/ with SPA fallback and /api/ reverse proxy
    ├── index.html               # Loads Inter font, title "Rampway — Execution-First Onboarding"
    ├── package.json             # React 19, Vite 6, Tailwind v4, lucide-react, recharts, zod
    ├── pnpm-workspace.yaml      # Approves esbuild build script for pnpm 11
    ├── vite.config.ts           # React + @tailwindcss/vite plugins, strict port 5173
    └── src/
        ├── App.tsx              # Role-based router, user switcher reload, Copilot & toast wiring
        ├── api.ts               # apiFetch with x-demo-user-id & typed ApiError
        ├── index.css            # Warm Minimalist Ops tokens & utility classes
        ├── types.ts             # TypeScript interfaces aligned with backend schemas
        ├── utils/
        │   ├── format.ts        # formatIST(), getTodayIST() & formatLabel()
        │   └── priority.ts      # Focus ranking, Bell due items, & Plan with Copilot prompts
        └── components/
            ├── TopBar.tsx       # Wordmark, demo pill, identity switcher, Bell, Copilot button
            ├── DueNotifications.tsx # Role-scoped Bell popover, Mark Done (HR/Mgr), in-memory toast
            ├── TodaysFocusCard.tsx  # Top-3 unblocked focus card + "Plan with Copilot"
            ├── JoinerView.tsx   # Joiner dashboard, POSH quiz modal, surveys, DSAR export
            ├── ManagerView.tsx  # Cohort table, redacted surveys, AI Review, Notion, Nudge
            ├── HRView.tsx       # 6 tabs: Overview (+ Add Joiner & Task modals), Action Queue
            │                    # (filters, sweep, demo clock), Audit Log, Policy Docs (+ POSH Quiz),
            │                    # MCP Hub (live tools), Journey Builder
            └── CopilotDrawer.tsx # Live role-scoped Copilot with daily per-user persistence
```

---

## 6. Local Setup & Running

### Prerequisites
- Python 3.12+ (single root `.venv/` only)
- Node.js 20+ with `pnpm` (or `npm`) — `frontend/Dockerfile` builds with `node:22-alpine`
- Docker (optional — for Qdrant server with true HNSW; otherwise falls back automatically to `./qdrant_storage`)

### Environment Variables
Copy `.env.example` to `.env` and fill in only the keys you want live:

```bash
cp .env.example .env
```

Placeholders in `.env.example`:
- `GROQ_API_KEY`, `GROQ_MODEL_FAST` (`openai/gpt-oss-20b`), `GROQ_MODEL_SMART` (`openai/gpt-oss-120b`)
- `FALLBACK_LLM_API_KEY`, `FALLBACK_LLM_BASE_URL` (default placeholder `https://api.groq.com/openai/v1`; overridden in live Azure deployment to the Microsoft Foundry OpenAI-compatible v1 endpoint for `gpt-4.1-mini`), `FALLBACK_LLM_MODEL`
- `QDRANT_URL` (`http://localhost:6333`), `QDRANT_API_KEY`
- `NOTION_API_KEY`, `NOTION_PARENT_PAGE_ID`
- `EMAIL_PROVIDER` (`resend` or `smtp`), `EMAIL_API_KEY`, `DEMO_EMAIL_FROM`, `DEMO_EMAIL_OVERRIDE`
- `DEMO_MODE` (`true`), `SQLITE_PATH` (`./backend/rampway.db`)

Additional container/runtime env vars read by code & Docker:
- `CORS_ORIGINS` — comma-separated allowed browser origins (defaults to local Vite/Compose origins in `backend/main.py`)
- `PORT` — HTTP bind port used by `backend/entrypoint.sh` (defaults to `8000`)
- `FASTEMBED_CACHE_PATH` — directory for cached FastEmbed ONNX models (set to `/app/.cache/fastembed` in Docker)

### One-Command Docker Setup

Run the full stack (`qdrant` on host port `6334`, `backend` on `8000`, `frontend` on `3000` behind nginx `/api/` proxy) with a single command (ensure `.env` exists — copy from `.env.example` if needed):

```bash
docker compose up --build
```

Open `http://localhost:3000`. SQLite data (`rampway_data`), Qdrant storage (`qdrant_data`), and FastEmbed model cache (`fastembed_cache`) persist in named Docker volumes across restarts. On startup, `backend/entrypoint.sh` seeds SQLite only if missing, waits up to ~15s for Qdrant (when `QDRANT_URL` is set), and runs `python -m backend.rag` automatically **only if** `rampway_policies` is missing or empty.

To reset to a fresh demo state:

```bash
docker compose down -v && docker compose up --build
```

### Start Commands (Manual Local Dev)

1. **Optional — Start Qdrant server (recommended when invoking MCP `search_policy_docs` alongside FastAPI):**
   ```bash
   docker run -d --name rampway-qdrant -p 6333:6333 -v "$(pwd)/qdrant_storage:/qdrant/storage" qdrant/qdrant
   ```
2. **Activate root `.venv` and install backend dependencies:**
   ```bash
   source .venv/bin/activate
   pip install -r backend/requirements.txt
   ```
3. **Seed SQLite database (idempotent):**
   ```bash
   python3 -m backend.seed
   ```
4. **Index policy PDFs into Qdrant (idempotent):**
   ```bash
   python3 -m backend.rag
   ```
5. **Run FastAPI backend (from repo root):**
   ```bash
   uvicorn backend.main:app --reload --port 8000
   ```
6. **Run frontend:**
   ```bash
   cd frontend
   pnpm install   # or npm install
   pnpm dev       # or npm run dev
   ```
   Open `http://localhost:5173`.

### Clean Demo Reset
```bash
rm -f backend/rampway.db backend/rampway.db-wal backend/rampway.db-shm
python3 -m backend.seed
```
Clear cached per-user Copilot history via **Clear** in the Copilot drawer or DevTools Console:
```js
Object.keys(localStorage).filter((k) => k.startsWith("rampway_copilot_")).forEach((k) => localStorage.removeItem(k));
```

---

## 7. Demo Accounts

All names, emails, phones, and scenarios are fictional demo records aligned with `docs/05_support_directory.pdf`.

| Demo ID | Name | Role | Entity | Manager | Key Seeded State |
| --- | --- | --- | --- | --- | --- |
| `hr_ananya` | Ananya Sharma | HR | Snapdeal | — | Org-wide view; also manages Rohan & Sneha |
| `mgr_rahul` | Rahul Verma | Manager | Snapdeal | — | Manages Aarav (overdue manager feedback) |
| `mgr_neha` | Neha Kapoor | Manager | Unicommerce | — | Manages Priya |
| `mgr_vikram` | Vikram Singh | Manager | Shipway | — | Manages Kabir |
| `emp_aarav` | Aarav Mehta | Joiner | Snapdeal | Rahul Verma | ~74% progress, `UNLOCKED`, First Win done (19d), blocked by manager feedback |
| `emp_priya` | Priya Nair | Joiner | Unicommerce | Neha Kapoor | ~43% progress, `UNLOCKED`, training & shadowing in progress |
| `emp_rohan` | Rohan Gupta | Joiner | Snapdeal | Ananya Sharma | ~91% progress, `UNLOCKED`, Day-30 survey (5/5), 90-day review approaching |
| `emp_sneha` | Sneha Iyer | Joiner | Stellaro | Ananya Sharma | ~35% progress, **`LOCKED`** (POSH & PII overdue), critical compliance risk |
| `emp_kabir` | Kabir Malhotra | Joiner | Shipway | Vikram Singh | ~61% progress, `UNLOCKED`, functional overview overdue |

---

## 8. Key API Endpoints

All `/api/*` endpoints except `/api/demo-users` require the `x-demo-user-id` header.

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| `GET` | `/health` | Public | Health check |
| `GET` | `/api/demo-users` | Public | Identity switcher user list |
| `GET` | `/api/employees` | Scoped | Role-scoped joiner summaries (`include_survey_penalty=False` for managers) |
| `GET` | `/api/employees/{id}/dashboard` | Self / Mgr / HR | Tasks, metrics, surveys (all 1–5 uniformly `"Submitted (HR-confidential)"` for managers), activity |
| `PATCH` | `/api/tasks/{task_id}` | Self (own) / Mgr / HR | Update task (`403` ownership, `409` dependency & `POSH` quiz lock) |
| `POST` | `/api/surveys` | Joiner / HR | Submit survey; `score <= 2` auto-escalates confidential draft to HR |
| `POST` | `/api/tasks/template` | HR only | Journey Builder task template + auto-assign |
| `GET` | `/api/hr/overview` | HR only | Org metrics, `manager_load`, `process_debt`, critical path |
| `GET` | `/api/hr/audit-logs` | HR only | Immutable append-only audit log |
| `GET` | `/api/employees/{id}/my-data` | Self / HR only | Mini-DSAR export (`403` for managers; excludes `manual_note`) |
| `GET/POST` | `/api/hr/demo-clock`, `/advance`, `/reset` | HR only | Demo clock (`+2d` advance auto-runs overdue sweep) |
| `POST` | `/api/hr/sweep` | HR only | Root-cause-only overdue sweep + time-based HR escalation |
| `GET/POST` | `/api/hr/posh-quiz`, `/generate`, `/{id}/approve` | HR only | Generate, edit, and publish POSH & PII proof quiz |
| `GET` | `/api/posh-quiz/active` | Authenticated | Fetch active quiz (answer keys stripped) |
| `POST` | `/api/posh-quiz/submit` | Joiner only | Deterministic Python grading (`403` non-joiner, `409` already passed) |
| `POST` | `/api/hr/joiners/draft-tasks`, `/api/hr/joiners` | HR only | Free-text role task drafting + create joiner (`pre_joining` if future date) |
| `GET/POST` | `/api/hr/policies`, `/upload` | HR only | List & upload/replace policy PDFs in Qdrant |
| `POST` | `/api/ai/review/{id}`, `/digest/{mgr}`, `/nudge-joiner/{id}` | Mgr / HR | Deduped drafts queued in `action_queue` (`pending_approval`; manager-safe priority/metrics) |
| `POST` | `/api/ai/copilot` | Authenticated | Live snapshot + Hybrid RAG + safety/injection guards + PII masking |
| `GET/POST` | `/api/action-queue`, `/{id}/approve`, `/{id}/dismiss` | Mgr / HR (`approve`/`dismiss` HR) | Manage drafts; live send failure persists `failed` + `Retry Send` |
| `POST` | `/api/briefs/{id}/sync-notion` | Mgr / HR | Upsert shared Living Brief via `stdio` Notion MCP (`manual_note` kept; surveys HR-confidential) |
| `GET` | `/api/mcp/status` | Authenticated | Connector registry (`401` if missing `x-demo-user-id`) |
| `GET` | `/api/mcp/tools` | HR only | Live `stdio` MCP tool discovery (`401` unauth, `403` non-HR) |

---

## 9. Verification

```bash
.venv/bin/python -m py_compile backend/*.py
.venv/bin/python -m backend.pii
.venv/bin/python -m backend.test_step2
cd frontend && npm run build
```

---

## 10. Future Roadmap (Post-Challenge)

- **PostgreSQL & Alembic migrations:** Move from SQLite (`./backend/rampway.db`) to managed PostgreSQL with versioned Alembic schema migrations.
- **Enterprise SSO / JWT authentication:** Replace the demo `x-demo-user-id` switcher with OIDC/SAML SSO and signed JWT session tokens.
- **Multi-HR entity scoping:** Scope HR permissions per AceVector entity (`Snapdeal`, `Unicommerce`, `Shipway`, `Stellaro`) alongside org-wide Super-HR roles.
- **Additional MCP adapters & local NER:** Wrap `hrms`, `lms`, `calendar`, and `github` as live MCP servers with scoped OAuth tokens, and layer local NER (e.g., Presidio/spaCy) ahead of `mask_pii()` for arbitrary free-text names.
