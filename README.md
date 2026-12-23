# Rampway

An execution-first, AI-native 90-day onboarding platform prototype for **AceVector** — connecting **New Joiners**, **Hiring Managers**, and the **HR Team** across Pre-joining, Day 1–30, and Day 30–90.

> **Status:** Clean foundation scaffold only. Database models, RAG pipeline, agents, and role-based dashboard features are intentionally deferred to upcoming steps.

## Repository Structure

```text
Rampway/
├── .env.example          # Environment configuration placeholders
├── .gitignore
├── backend/
│   ├── main.py           # Minimal FastAPI app with CORS + GET /health
│   └── requirements.txt  # Minimal pinned-safe Python dependencies
├── docs/                 # Sample demo onboarding policy PDFs
│   ├── 01_day1_welcome_guide.pdf
│   ├── 02_posh_and_pii_policy.pdf
│   ├── 03_it_access_and_setup_faq.pdf
│   ├── 04_acevector_ecosystem_overview.pdf
│   └── 05_support_directory.pdf
├── frontend/             # Minimal React + TypeScript + Vite scaffold
└── README.md
```

## Planned Stack
- **Backend:** FastAPI, SQLAlchemy (SQLite), Pydantic, python-dotenv
- **AI / RAG / Agents:** Groq (`openai` SDK), Qdrant (`qdrant-client[fastembed]`), MCP (`mcp`), `agent-framework`, `pypdf`
- **Frontend:** React, TypeScript, Vite, `lucide-react`, `zod`, `recharts`
- **Integrations (optional):** Notion, Resend/SMTP

## Local Setup & Run

### 1. Environment Variables
```bash
cp .env.example .env
# Fill in API keys when ready (DEMO_MODE=true is enabled by default)
```

### 2. Backend (uses existing root `.venv/`)
```bash
source .venv/bin/activate
pip install -r backend/requirements.txt
uvicorn backend.main:app --reload --port 8000
```
Health check: `http://localhost:8000/health` → `{"status": "ok", "app": "Rampway"}`

### 3. Frontend
```bash
cd frontend
pnpm install
pnpm dev
```
App URL: `http://localhost:5173` (shows `"Rampway — Ready"`).

