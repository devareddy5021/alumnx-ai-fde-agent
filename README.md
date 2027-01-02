# Alumnx AI Labs — Conversational Career & Knowledge Assistant

An enterprise-ready, **WhatsApp-style AI conversational assistant** built for **Alumnx AI Labs**. It delivers verified Knowledge Base answers (with persistent DB-backed caching), privacy-first resume-to-job matching through the Alumnx Jobs MCP portal, full per-stage AI cost transparency (USD & INR), password-free **Add User** profile switching, and an open analytics & KB sync dashboard (`/admin`).

> **Executive Summary:** Learners open straight into chat with **zero login or password**—can add/switch demo user profiles by name—and get verified answers and personalized ranked job matches. Teams get full visibility into question trends, customer satisfaction (**Human Provided** vs. **AI Evaluated**), and audited AI spend reconciled down to every individual API call.

---

## Documentation Guides Included

| Document | Audience | Contents |
|---|---|---|
| [`Alumnx_AI_FDE_Agent_Architecture_Updated.pdf`](./Alumnx_AI_FDE_Agent_Architecture_Updated.pdf) | Solution Architects | Updated agent flowchart (with persistent DB KB cache & 2-turn router), Vercel Services system diagram, token pricing, and read-only tool policy. |
| [`tech_stack_and_design_decisions.pdf`](./tech_stack_and_design_decisions.pdf) | Technical Reviewers & Clients | Tech stack breakdown, Plain Python vs. LangChain/LangGraph, design trade-offs, client Q&A, and scale upgrade path. |

---

## Key Capabilities & Business Value

### 1. Grounded Knowledge Base Chat (Zero-Guessing RAG)
- Answers questions **strictly** from official Alumnx AI Labs Knowledge Base documents—never fabricates dates, fees, cohort details, or URLs.
- **Hybrid Retrieval:** Combines semantic vector similarity (`55%`) with keyword overlap (`45%`), query synonym expansion (e.g., *fees / price / cost / GST*), and an exact-phrase boost (`+0.15`).
- **Relevance Gate & Safe Abstention:** If the best matching section falls below `KB_MIN_RELEVANCE_SCORE` (default `0.28`), the assistant explicitly informs the user it does not have that information in the verified Knowledge Base instead of guessing—saving LLM cost and protecting brand trust.
- **Verifiable Citations:** Every grounded reply includes expandable KB source cards showing the section title, relevance score, and snippet.
- **Persistent DB-Backed KB Caching:** Exact normalized repeat KB questions return immediately at **0 tokens / ₹0.00** (skipping `intent_routing`, `kb_embedding`, `kb_synthesis`, `memory_summary`, and `sentiment_eval`). Cache keys include a SHA-256 fingerprint of current `kb_chunks` IDs, so re-syncing the Google Doc in `/admin` automatically invalidates stale replies.
- **Persistent Multi-Turn Memory:** Maintains conversation history per user plus a rolling summary refreshed automatically every 4 messages (starting at message 6) for coherent follow-up questions across sessions. `intent_routing` trims history to the last 2 turns to prevent unnecessary token growth.

### 2. Privacy-First Resume Analysis & Job Matching (MCP)
- **In-Chat Resume Upload:** Learners attach `.pdf` or `.docx` resumes (up to `5 MB`) directly via the paperclip button.
- **Strict In-Memory Processing:** Uploaded files are validated (extension, MIME type, size) and parsed **exclusively in RAM**—raw PDF/Word files are **never saved to disk or cloud storage**.
- **Automatic PII Redaction:** Emails, phone numbers (preserving employment year ranges such as `2020-2024`), LinkedIn/GitHub/social/portfolio URLs, and personal lines (address, DOB, gender) are stripped and replaced with `[REDACTED_*]` tokens **before** text reaches the LLM or MCP server.
- **Hard-Enforced Read-Only MCP Allowlist:** The backend permits only `search_jobs_by_resume` and `search_jobs_by_keyword`. Mutating or unknown tools such as `post_job` or `delete_job` raise `MCPToolNotAllowedError` in code *before* any network call is attempted.
- **Weighted 45 / 30 / 15 / 10 Job Ranking:** Deduplicates jobs by URL, preserves exact Alumnx portal links verbatim, highlights matched skills and skill gaps, and scores every recommendation:
  - **45%** Skill overlap
  - **30%** Role & project relevance
  - **15%** Experience level fit
  - **10%** Location / remote preference
- **User Data Control (`/profile`):** Learners can inspect the extracted non-PII career summary (skills, experience, target roles) and delete individual profiles or all saved profiles with one click.

### 3. Open Analytics, Sentiment Integrity & Cost Transparency (`/admin`)
- **Zero-Login Access:** Accessible directly via `/admin` or the **Analytics Dashboard** button in the sidebar (no password or login screen required).
- **Audited Token & Cost Metering:** Every single Gemini call—including `intent_routing`, **`kb_embedding`**, `kb_synthesis`, `resume_extraction`, `memory_summary`, and `sentiment_eval`—is logged with input/output tokens, latency, model ID, and estimated USD cost (displayed in INR `₹` using a configurable exchange rate).
- **Automatic Ledger Reconciliation:** A live **Ledger Check** confirms that dashboard KPI totals match the exact sum of raw rows in the `llm_calls` database table.
- **Honest Dual-Source Sentiment Separation:**
  - **Human Provided:** Explicit user clicks (*Happy / Neutral / Not happy*, click again to undo/clear). Always takes priority per message.
  - **AI Evaluated:** Asynchronous background evaluation triggered *only* when no human rating exists.
  - **Unreplied / Pending:** Tracked transparently until rated or evaluated.
  - Enforced at the database level via `CHECK` constraints so sources can never be mixed.
- **Self-Service KB Sync:** Admins can paste a shared Google Doc URL directly inside `/admin` to re-chunk, re-embed, and refresh the Knowledge Base without redeploying code.
- **Optional LangSmith Tracing:** Set `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY` for nested trace observability (only redacted resume text is ever traced; `llm_calls` remains the authoritative billing ledger).

### 4. Responsive WhatsApp-Style User Experience
- Clean desktop split-pane layout and mobile-first slide-over chat drawer (`100dvh`, safe-area viewport).
- Optimistic message bubbles, live token/INR cost indicator in the header, collapsible per-message stage-wise cost breakdowns, and one-click conversation deletion (cascades across messages, logs, feedback, and linked resume summary).

---

## System Architecture

```mermaid
flowchart TB
    subgraph Client["Presentation Layer (Next.js 15 · React 19 · Tailwind · Recharts)"]
        UI_Chat["/  WhatsApp Chat UI"]
        UI_Profile["/profile  Saved Resume Profiles"]
        UI_Admin["/admin  Analytics & KB Sync"]
    end

    subgraph API["API & Security Layer (FastAPI)"]
        GW["main.py — CORS · Pydantic · Rate Limiter (30/min) · bcrypt/JWT · Admin Gate"]
    end

    subgraph Core["Agent Orchestration (Plain Python)"]
        Orch["AgentOrchestrator — Intent Router · Memory Summary · Async Sentiment"]
        KB["kb_service.py — Hybrid RAG (55/45) & Relevance Gate"]
        Res["resume_parser.py — RAM-Only Parser + PII Redaction"]
        MCP["mcp_client.py — Read-Only Allowlist"]
        Rank["job_ranker.py — 45/30/15/10 Scorer"]
        LLM["llm_client.py — Metered Gemini REST Client"]
    end

    subgraph Ext["External Services (Server-Side Only)"]
        Gemini["Google Gemini API (Chat & Embeddings)"]
        AlumnxMCP["Alumnx Jobs MCP Server"]
        GDocs["Google Docs Export (KB Sync)"]
        LS["LangSmith (Optional Tracing)"]
    end

    DB[("Database: PostgreSQL / SQLite\n7 Normalized Tables")]

    Client -->|"HTTPS REST + JWT"| GW
    GW --> Orch
    Orch --> KB
    Orch --> Res
    Res --> MCP
    MCP --> Rank
    Orch --> LLM
    KB --> LLM
    LLM --> Gemini
    MCP -->|"search_jobs_* only (post_job BLOCKED)"| AlumnxMCP
    KB --> GDocs
    Orch -.->|"Redacted spans only"| LS
    LLM --> DB
    Orch --> DB
    KB --> DB
```

---

## Security, Privacy & Compliance Guarantees

| Safeguard | Implementation |
|---|---|
| **No Client-Side Secrets** | `GEMINI_API_KEY`, `ALUMNX_MCP_URL`, `DATABASE_URL`, `JWT_SECRET`, and optional `LANGSMITH_API_KEY` remain strictly server-side. |
| **Access Control (Demo Mode)** | Login/signup UI and `/api/auth/login` + `/api/auth/register` routes are removed for frictionless access. Visitors auto-load `guest@alumnx.local` and can create/switch non-admin profiles via `X-User-Id` (`GET/POST /api/users`). Existing `is_admin=True` accounts are hidden and cannot be selected via `X-User-Id`. |
| **Per-User Data Isolation** | Every conversation, message, feedback action, and resume profile is scoped to the active user ID. |
| **One-Click Cascade Delete** | Deleting a conversation removes its rows across `messages`, `llm_calls`, `feedback`, and `resume_profiles` (`ON DELETE CASCADE`, enforced on both PostgreSQL and SQLite). |
| **Read-Only MCP Allowlist** | Only `search_jobs_by_resume` and `search_jobs_by_keyword` may execute; all other tool names raise `MCPToolNotAllowedError` prior to any HTTP request. |
| **Ephemeral Resume Handling** | `.pdf`/`.docx` uploads are parsed strictly in memory, size-capped (`MAX_UPLOAD_MB`), MIME-checked, and never persisted. Contact PII is redacted prior to external calls. |
| **Prompt Injection Defense** | Untrusted user messages, retrieved KB chunks, and resume text are isolated inside XML delimiters (`<knowledge_base_context>`, `<resume_data>`) with strict grounding instructions. |
| **Rate Limiting** | In-memory sliding-window per-IP limiter (`RATE_LIMIT_PER_MINUTE`) protects chat and resume upload endpoints. |

---

## Database Schema (7 Normalized Tables)

Defined in [`backend/app/db/models.py`](./backend/app/db/models.py) via SQLAlchemy (works seamlessly with SQLite locally and PostgreSQL in production):

| Table | Purpose | Key Integrity Rules |
|---|---|---|
| `users` | Registered learner and admin accounts | Unique lowercased `email`; `bcrypt` `password_hash`; `is_admin` flag. |
| `conversations` | Chat threads & rolling memory summary | Owned by `user_id`; cascade-deletes all child records. |
| `messages` | User & assistant turns, categories, citations/jobs JSON | `CHECK` constraint restricts `role` to `user` or `assistant`. |
| `llm_calls` | Stage-wise token, latency & USD cost ledger | Records **all** LLM stages including `kb_embedding`. |
| `feedback` | Explicit ratings & background AI evaluations | `CHECK` constraints enforce `sentiment` (`happy`/`neutral`/`not_happy`) and `source` (`human_provided`/`ai_evaluated`). |
| `resume_profiles` | Extracted non-PII skills, experience & target roles | Never stores raw PDF/DOCX bytes or redacted contact info. |
| `kb_chunks` | Chunked Knowledge Base text + embedding vector JSON | Shared across users; replaced cleanly per `doc_source` on sync. |

---

## API Endpoints Reference

| Method & Path | Auth | Description |
|---|---|---|
| `GET /api/health` | Public | Returns service status, configured model ID, MCP/Gemini/LangSmith flags, and KB chunk count. |
| `GET /api/auth/me` | Public | Returns the active user (`X-User-Id` non-admin match, or auto-created `guest@alumnx.local`). |
| `GET /api/users` | Public | Lists non-admin users for the password-free sidebar switcher. |
| `POST /api/users` | Public | Creates a new non-admin user from `full_name` and optional `email` (no password). |
| `GET /api/profile` | User / Guest | Returns account info, chat count, and saved non-PII resume profiles. |
| `DELETE /api/profile/resumes/{id}` | User / Guest | Deletes a single saved resume profile. |
| `DELETE /api/profile/resumes` | User / Guest | Deletes all saved resume profiles for the active user. |
| `GET /api/conversations` | User / Guest | Lists the active user's chats with token and USD cost totals. |
| `POST /api/conversations` | User / Guest | Creates a new conversation. |
| `GET /api/conversations/{id}` | User / Guest | Returns messages, citations, job cards, human feedback, and per-stage usage. |
| `DELETE /api/conversations/{id}` | User / Guest | Deletes the conversation and cascades to messages, logs, feedback, and resume summary. |
| `POST /api/conversations/{id}/messages` | User / Guest | Checks KB cache first; otherwise routes text (2-turn history), runs RAG/MCP, and triggers async sentiment eval. |
| `POST /api/conversations/{id}/resume` | User / Guest | Parses a `.pdf`/`.docx` resume in memory, redacts PII, searches MCP, and returns top 5 ranked jobs. |
| `POST /api/messages/{id}/feedback` | User / Guest | Records or updates explicit `human_provided` sentiment (`happy`, `neutral`, `not_happy`). |
| `DELETE /api/messages/{id}/feedback` | User / Guest | Clears/undoes an explicit `human_provided` rating. |
| `GET /api/admin/analytics` | Public | Returns KPIs, question types, dual-source sentiment, stage costs, trends, and ledger reconciliation. |
| `POST /api/admin/kb/ingest` | Public | Ingests raw text or a `docs.google.com` document URL into `kb_chunks` (auto-invalidates KB cache). |

---

## Project Structure

```text
.
├── .env.example                           # Environment variables template (never commit .env!)
├── docker-compose.yml                     # Local Postgres (pgvector) + backend + frontend stack
├── vercel.json                            # Vercel Services routing (/api/* -> backend, /* -> frontend)
├── sample.pdf                             # Plain-English guide + 4 vector architecture diagrams
├── user_journey_explained.pdf             # 8 user journeys with step-by-step flow diagrams
├── kb/
│   └── official_alumnx_kb.txt             # Official Alumnx Knowledge Base text export
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py                        # FastAPI entry point & all REST endpoints
│   │   ├── core/
│   │   │   ├── config.py                  # Env-based settings & default pricing table
│   │   │   ├── pricing.py                 # USD cost estimation per 1M tokens
│   │   │   ├── security.py                # bcrypt, JWT, and sliding-window rate limiter
│   │   │   └── tracing.py                 # Optional LangSmith nested tracing helper
│   │   ├── db/
│   │   │   ├── database.py                # SQLAlchemy engine (SQLite local / Postgres prod)
│   │   │   └── models.py                  # 7-table schema with CHECK & CASCADE rules
│   │   ├── agent/
│   │   │   ├── orchestrator.py            # Plain Python router, memory, resume & sentiment flows
│   │   │   └── prompts.py                 # Prompt-injection-safe XML-delimited system prompts
│   │   ├── services/
│   │   │   ├── llm_client.py              # Metered Gemini REST client (chat + embeddings)
│   │   │   ├── kb_service.py              # Chunking, Google Docs fetch & hybrid RAG search
│   │   │   ├── resume_parser.py           # In-memory PDF/DOCX parser + PII redactor
│   │   │   ├── mcp_client.py              # Read-only Alumnx Jobs MCP client (allowlisted)
│   │   │   ├── job_ranker.py              # URL dedupe + 45/30/15/10 weighted scorer
│   │   │   └── analytics_service.py       # Dual-source sentiment & ledger reconciliation
│   │   └── scripts/ingest_kb.py           # CLI tool to ingest local file or Google Doc URL
│   └── tests/test_core.py                 # Automated pytest suite
└── frontend/
    ├── Dockerfile
    ├── next.config.ts
    ├── tailwind.config.ts
    └── src/
        ├── app/
        │   ├── page.tsx                   # WhatsApp-style chat workspace (/)
        │   ├── profile/page.tsx           # Saved non-PII resume profiles (/profile)
        │   └── admin/page.tsx             # Admin Analytics & KB Sync (/admin)
        ├── components/                    # ChatSidebar, MessageBubble, JobCards, AdminCharts
        └── lib/                           # Typed API client, INR currency formatter, TS interfaces
```

---

## Configuration & Environment Variables

Copy `.env.example` to `.env` for local runs. In production, configure these securely in your hosting provider dashboard (never commit `.env`).

| Variable | Default / Required | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | Required (live mode) | Google Gemini API key (also supports `GEMINI_FDE_TALENT_HUNT_KEY`). |
| `GEMINI_BASE_URL` | Google default | Custom proxy URL (required when using Alumnx FDE Talent Hunt credit keys). |
| `GEMINI_MODEL_ID` | `gemini-3.1-flash-lite` | Configurable chat, routing, extraction, and sentiment model. |
| `GEMINI_EMBED_MODEL_ID` | `gemini-embedding-2` | Configurable embedding model (`768` dimensions via `GEMINI_EMBED_DIMENSIONS`). |
| `GEMINI_THINKING_LEVEL` | `minimal` | Thinking level sent for `gemini-3*` models. |
| `MODEL_PRICING_JSON` | Built-in defaults | Optional JSON override for USD per 1M input/output tokens. |
| `ALUMNX_MCP_URL` | Required (for jobs) | Personal Alumnx Jobs MCP server link (`https://alumnx.com/jobs` → *Connect through MCP*). |
| `MCP_TIMEOUT_SECONDS` | `8` | Request timeout for MCP tool calls. |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | Required for `/admin` | Initial admin credentials seeded at startup (see rotation note below). |
| `JWT_SECRET` | **Change in prod** | Long random signing secret for HS256 JWT tokens. |
| `JWT_EXPIRE_HOURS` | `24` | Login token lifetime in hours. |
| `DATABASE_URL` | `sqlite:///./alumnx_agent.db` | SQLite locally; PostgreSQL (`postgresql://...`) in production. |
| `CORS_ORIGINS` | `http://localhost:3000` | Comma-separated allowed frontend origins. |
| `USD_TO_INR_RATE` / `NEXT_PUBLIC_USD_TO_INR_RATE` | `93.66` | USD → INR display conversion rate (backend & frontend). |
| `KB_MIN_RELEVANCE_SCORE` / `KB_TOP_K` | `0.28` / `5` | Retrieval relevance gate threshold and chunk count passed to Gemini. |
| `ALUMNX_KB_DOC_URL` | Optional | Default Google Docs URL for KB sync. |
| `MAX_UPLOAD_MB` / `RATE_LIMIT_PER_MINUTE` | `5` / `30` | Max resume upload size and per-IP request limit. |
| `DEMO_MODE` | `false` | Enables offline mock responses when `GEMINI_API_KEY` is unset (testing only). |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | Backend base URL for the frontend (leave blank for same-origin Vercel Services). |
| `LANGSMITH_TRACING` / `LANGSMITH_API_KEY` / `LANGSMITH_PROJECT` | `false` / optional | Enables optional nested trace logging with redacted payloads only. |

> **Admin Password Rotation Note:** `_seed_admin_if_configured()` creates the admin account only when `ADMIN_EMAIL` does not yet exist in the database. If you change `ADMIN_PASSWORD` later, restart the backend after either updating that user's `password_hash` in the database, using a new `ADMIN_EMAIL`, or (in local dev only) deleting `backend/alumnx_agent.db` for a fresh seed. Always restart the backend after editing `.env`.

---

## Local Setup & Quick Start

### Option 1: Run Locally (SQLite — Zero DB Setup)

1. **Configure Environment:**
   ```bash
   cp .env.example .env
   # Edit .env with GEMINI_API_KEY, ALUMNX_MCP_URL, ADMIN_EMAIL, ADMIN_PASSWORD, and JWT_SECRET
   ```

2. **Start the Backend (FastAPI):**
   ```bash
   cd backend
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   uvicorn app.main:app --reload --port 8000
   ```

3. **Ingest the Official Knowledge Base:**
   ```bash
   cd backend
   # From local text/markdown export:
   python -m app.scripts.ingest_kb --file ../kb/official_alumnx_kb.txt
   # Or from a publicly shared Google Doc URL:
   python -m app.scripts.ingest_kb --doc-url "https://docs.google.com/document/d/<DOC_ID>/edit"
   ```
   *(Admins can also run KB sync directly from `/admin`.)*

4. **Start the Frontend (Next.js):**
   ```bash
   cd frontend
   npm install
   npm run dev
   ```

5. **Open the App:**
   - Chat UI: `http://localhost:3000`
   - Saved Resumes / Profile: `http://localhost:3000/profile`
   - Admin Analytics & KB Sync: `http://localhost:3000/admin`
   - Interactive API Docs (Swagger): `http://localhost:8000/docs`

### Option 2: Run with Docker Compose (PostgreSQL + pgvector)

```bash
cp .env.example .env
# Edit .env with your API keys and admin credentials
docker compose up --build
```

---

## Cloud Deployment (Vercel Services)

- Connect the repository to Vercel; [`vercel.json`](./vercel.json) builds both `frontend/` (Next.js) and `backend/` (FastAPI) under a single domain and routes `/api/*` directly to the backend.
- Provision a managed PostgreSQL database on **Supabase** or **Neon** and set `DATABASE_URL` in your Vercel project settings.
- Add the remaining server-side secrets (`GEMINI_API_KEY`, `ALUMNX_MCP_URL`, `JWT_SECRET`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`, and optional `GEMINI_BASE_URL` / `LANGSMITH_*`) in the Vercel dashboard. Leave `NEXT_PUBLIC_API_URL` blank for same-origin calls.

---

## Automated Verification & Testing

Run the pytest suite (uses an isolated in-memory SQLite database and `DEMO_MODE`):

```bash
cd backend
pytest -v
```

Coverage includes:
- Read-only MCP allowlist enforcement (`post_job` and unknown tools blocked before network access)
- Markdown & JSON MCP payload normalization
- PII contact-detail redaction (emails, phones, social URLs, personal lines; preserves year ranges)
- Resume file validation & in-memory `.docx` archive parsing
- Weighted job re-ranking (`45/30/15/10`), URL deduplication, skill gaps, and verbatim portal links
- Heading-aware KB chunking, hybrid retrieval, relevance gating, and safe abstention
- Token pricing math, `llm_calls` metering (including embeddings), and analytics ledger reconciliation
- Database `CHECK` constraints separating `human_provided` vs. `ai_evaluated`
- `bcrypt` password hashing, JWT round-trip verification, and per-IP rate limiting
- Optional LangSmith tracing no-op and active span recording

---

## Operational Notes

- **Embeddings Storage:** Vectors are stored as JSON in `kb_chunks.embedding_json` and scored via cosine similarity in Python so local SQLite and production PostgreSQL behave identically without extra extension requirements.
- **Rate Limiter Scope:** `SlidingWindowRateLimiter` operates in memory per process; in multi-worker production setups, consider placing a shared store (e.g., Redis or edge WAF) in front of the API.
- **Feedback Undo Behavior:** Undoing a `human_provided` rating deletes that row without automatically re-running the skipped background AI sentiment evaluation for that message.
- **Troubleshooting Admin Login:** Verify `ADMIN_EMAIL` / `ADMIN_PASSWORD` in your environment, confirm `/api/health` is reachable, and remember that changes to `ADMIN_PASSWORD` require updating the existing user's hash (or re-seeding a fresh local DB).
