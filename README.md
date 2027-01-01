# Alumnx AI Labs — Conversational Agent

A WhatsApp-style AI conversational agent built for the **Alumnx AI Labs AI FDE Talent Hunt** that combines:

1. **Scope 1 — Knowledge-Based Chat + Token & Cost Tracking:** Grounded Q&A strictly from the official Alumnx AI Labs Knowledge Base (with hybrid cosine + keyword retrieval, relevance gate, safe abstention, and section citations), persistent multi-turn history & rolling memory across sessions, and stage-wise input/output token + USD cost logging (**including embedding calls**).
2. **Scope 2 — Resume Analysis & Job Recommendations (MCP):** In-chat PDF / Word (`.docx`) resume upload parsed **strictly in memory**, contact-detail PII redaction *before* querying the Alumnx Jobs MCP server through a **read-only allowlist** (`search_jobs_by_resume`, `search_jobs_by_keyword` only — `post_job` is hard-blocked in code), and custom **45/30/15/10** weighted re-ranking with matched skills, gap skills, and exact portal links.
3. **Scope 3 — Analytics Dashboard, Feedback & Sentiment:** Admin-protected `/admin` dashboard showing question categories, sentiment distribution, clearly differentiated **Human Provided** (*Happy / Neutral / Not happy* buttons) vs. **AI Evaluated** sentiment (async fallback only when no human rating exists), daily token & cost trends, stage-wise usage, conversation-level analytics, and an automatic **ledger reconciliation check** confirming dashboard totals match raw `llm_calls` rows.

---

## Architecture Overview

```
Next.js + Tailwind + Recharts (/) WhatsApp Chat & (/admin) Analytics Dashboard
                               │  HTTPS REST + JWT
                               ▼
              FastAPI Backend (Validation, Rate Limit, Auth)
                               │
     ┌─────────────────────────┴─────────────────────────┐
     ▼                                                   ▼
Agent Orchestrator (Plain Python Router)         Metered Gemini Client
 ├─ Path A: Hybrid KB RAG + Citations            (Configurable Model IDs)
 ├─ Path B: In-Memory Resume Parser + PII         Logs tokens & USD cost for
 │          Redaction → MCP Allowlist → Ranker    EVERY stage incl. embeddings
 └─ Path C: Follow-Up Memory + Async Sentiment
                               │
                               ▼
   PostgreSQL + pgvector (Prod) / SQLite (Local) · 7 Normalized Tables
   (users, conversations, messages, llm_calls, feedback, resume_profiles, kb_chunks)
```

---

## Project Structure

```text
.
├── .env.example                 # Template env vars (never commit real secrets!)
├── docker-compose.yml           # Local Postgres+pgvector + backend + frontend
├── render.yaml                  # Render blueprint for FastAPI backend
├── kb/sample_kb.md              # Synthetic placeholder ONLY for local tests
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI endpoints (auth, chat, resume, feedback, admin)
│   │   ├── core/                # Config, configurable pricing, bcrypt/JWT, rate limiter
│   │   ├── db/                  # SQLAlchemy engine & 7-table schema w/ CHECK constraints
│   │   ├── services/            # Gemini client, KB RAG, resume parser, MCP client, ranker, analytics
│   │   ├── agent/               # Prompt-injection-safe prompts & plain Python orchestrator
│   │   └── scripts/ingest_kb.py # CLI to ingest the official Alumnx Google Doc
│   └── tests/test_core.py       # Automated pytest suite
└── frontend/
    └── src/
        ├── app/page.tsx         # WhatsApp-style chat workspace
        ├── app/admin/page.tsx   # Admin-only Analytics Dashboard & KB Sync
        ├── components/          # Sidebar, MessageBubble, JobCards, AuthModal, AdminCharts
        └── lib/                 # Typed API client & interfaces
```

---

## Security & Rules Compliance

- **No Secrets in Code:** `GEMINI_API_KEY`, `ALUMNX_MCP_URL`, `DATABASE_URL`, `JWT_SECRET`, and optional `LANGSMITH_API_KEY` live strictly in server-side environment variables.
- **Read-Only MCP Allowlist:** `backend/app/services/mcp_client.py` explicitly allows only `search_jobs_by_resume` and `search_jobs_by_keyword`. Calling `post_job` raises `MCPToolNotAllowedError` before any network request.
- **Safe Resume Handling:** Files are validated (`.pdf`/`.docx`, MIME type, max 5 MB), parsed strictly in memory, never saved to disk or object storage, and contact details (emails, phone numbers, social/portfolio URLs) are redacted **before** calling `search_jobs_by_resume`.
- **Per-User Isolation & Admin Gate:** Users can only view/delete their own conversations. Deleting a conversation cascades to its messages, logs, feedback, and resume summary. `/admin` and `/api/admin/*` require an admin JWT.
- **Prompt Injection Defense:** KB chunks and untrusted resume text are wrapped in XML delimiters with strict grounding rules.

---

## Quick Start (Local Development)

### 1. Configure Environment Variables
```bash
cp .env.example .env
```
Fill in your real server-side values in `.env`:
- `GEMINI_API_KEY` (and adjust `GEMINI_MODEL_ID` / `GEMINI_EMBED_MODEL_ID` if needed)
- `ALUMNX_MCP_URL` (your personal link from `https://alumnx.com/jobs` → *Connect through MCP*)
- `ADMIN_EMAIL` & `ADMIN_PASSWORD` (for logging into `/admin`)
- `JWT_SECRET` (any long random string)
- Optional **LangSmith tracing**: set `LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY`, and `LANGSMITH_PROJECT` to capture nested traces of routing, embeddings, KB retrieval, MCP tool calls, and sentiment evaluation (only redacted resume text is traced; the `llm_calls` DB table remains the billing/reconciliation source of truth).

### 2. Run Backend (FastAPI)
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### 3. Ingest the Official Alumnx Knowledge Base
Ingest the Google Doc (must be readable via link) or a local `.md`/`.txt` export:
```bash
cd backend
python -m app.scripts.ingest_kb --doc-url "https://docs.google.com/document/d/12lz4L7rbOod86ouZ_ir5pd_uwySbnuw6uUKwNaZcd84/edit?usp=sharing"
# Or from a local text/markdown export:
python -m app.scripts.ingest_kb --file ../path/to/official_alumnx_kb.txt
```
Admins can also sync the Google Doc URL directly from the `/admin` dashboard.

### 4. Run Frontend (Next.js)
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:3000` for the WhatsApp-style chat and `http://localhost:3000/admin` for the Analytics Dashboard.

---

## Run with Docker Compose (Postgres + pgvector)
```bash
cp .env.example .env
# Edit .env with your keys
docker compose up --build
```

---

## Deployment Guide

- **Database:** Create a free PostgreSQL database on **Supabase** or **Neon** and enable the `pgvector` extension if desired. Set `DATABASE_URL` on the backend.
- **Backend (Render / Railway):** Deploy `backend/` using the included `render.yaml` blueprint (start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`). Add `GEMINI_API_KEY`, `ALUMNX_MCP_URL`, `DATABASE_URL`, `JWT_SECRET`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`, and `CORS_ORIGINS` (your Vercel URL).
- **Frontend (Vercel):** Import `frontend/`, set `NEXT_PUBLIC_API_URL` to your deployed backend URL, and deploy.

---

## Running Automated Tests

```bash
cd backend
pytest -v
```

Tests verify:
- MCP allowlist blocks `post_job` (and any unknown tool) before network access
- PII contact-detail redaction strips emails, phones, LinkedIn/GitHub URLs, and personal lines
- Resume validation rejects invalid extensions and oversized files; parses real `.docx` archives in memory
- Weighted job re-ranking (45/30/15/10), URL deduplication, skill gaps, and verbatim portal links
- Hybrid KB chunking, retrieval relevance gating, and safe abstention when facts are missing
- Database `CHECK` constraints enforce `human_provided` vs `ai_evaluated` separation
- Token/cost metering logs every stage including embeddings, and analytics totals reconcile with `llm_calls`
- Authentication hashing, JWT verification, and rate limiting
