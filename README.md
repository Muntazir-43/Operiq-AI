# Nexus AI

**Permission-aware internal enterprise AI knowledge assistant and support operations workspace.**

Nexus AI is a full-stack MVP built with **Next.js (App Router, TypeScript, Tailwind CSS, shadcn/ui)**, **FastAPI**, **SQLite + SQLAlchemy 2.0 + Alembic**, **ChromaDB**, **FastEmbed (ONNX Runtime)**, and a provider-agnostic **OpenAI-compatible LLM integration** (verified with Google AI Studio / Gemini).

---

## Overview

### Problem Statement

Organizational policies, onboarding procedures, SLA playbooks, and support ticket records are commonly scattered across PDFs, Word documents, text files, and separate operational tools. Employees spend time manually searching documents or messaging other departments, while keyword search struggles with natural-language questions and cannot enforce per-role access boundaries.

### Solution

Nexus AI centralizes company knowledge and internal support triage into a single conversational workspace where:

- Every question is answered using **role-filtered dense retrieval** against uploaded organizational documents in ChromaDB.
- Every cited answer carries **deterministically validated source references** (document title, page/section, and retrieved excerpt) rather than ungrounded claims.
- Insufficient evidence triggers **explicit abstention** instead of fabricated policy answers.
- Authorized support staff and managers can triage support tickets, generate grounded AI ticket summaries, ask ticket-specific questions, and inspect live SQLite operational metrics.

---

## Key Features

- **AI Knowledge Assistant:** Multi-turn conversational workspace with persisted per-user chat history, welcome screen with suggested prompts, clickable citation chips, slide-over source excerpt inspection, copy-to-clipboard, and explicit abstention callouts.
- **Role-Based Access Control (Backend-Enforced):** Four roles (`employee`, `support_agent`, `manager`, `admin`) enforced independently on every FastAPI endpoint and inside every ChromaDB retrieval query via scalar boolean ACL metadata.
- **Knowledge Base Management (Admin):** Streaming-validated upload (`PDF`, `DOCX`, `TXT`, max 10 MB, magic-byte/ZIP checks, SHA-256 deduplication), configurable per-role document visibility, live indexing status, search/filter, and safe multi-step deletion with failure recovery (`deleting` / `delete_failed`).
- **Support Ticket Assistant:** Paginated queue with search (key, subject, description, requester), status and priority filtering, ticket creation with collision-safe sequential `NX-1xx` keys, server-validated status transitions, role-governed assignment, grounded AI ticket summaries persisted to SQLite, and single-ticket AI Q&A.
- **Manager Overview:** Live operational metrics calculated directly from SQLite (`COUNT` / `GROUP BY`) with ticket-creation date filters (`All time`, `Last 30 days`, `Last 7 days`), status & priority distribution bars, team workload breakdown, active high/urgent attention queue, and recent ticket activity.
- **Security Foundations:** Argon2id password hashing, HttpOnly `SameSite=Lax` JWT cookies (`Secure` in production), double-submit CSRF tokens + trusted Origin checks, IP/account login rate limiting (`429` + `Retry-After`), prompt-injection XML delimiter escaping, sanitized `422` validation errors, and fail-closed demo seeders.

---

## Architecture Overview

```text
Browser (Next.js App Router, :3000)
   │  HttpOnly JWT Cookie + X-CSRF-Token Header
   │  Next.js rewrites (/api/v1/*, /health/*)
   ▼
FastAPI Backend (:8000)
   ├── Auth & RBAC (Argon2id, PyJWT, CSRF, Rate Limiter)
   ├── Knowledge Base & RAG Pipeline
   │     ├── PyMuPDF / python-docx / UTF-8 loader + chunker
   │     ├── FastEmbed ONNX (BAAI/bge-small-en-v1.5, local data/model_cache/)
   │     ├── ChromaDB persistent vector store (role_* metadata pre-filtering)
   │     └── Deterministic citation reference validation + abstention
   ├── Support Tickets & Live Overview Aggregations
   ├── SQLite (SQLAlchemy 2.0 async + Alembic migrations, WAL mode)
   └── OpenAI-Compatible LLM Service (Google AI Studio / Gemini, Groq, etc.)
```

For full component diagrams, data flow, database schema, and RAG internals, see [docs/architecture.md](docs/architecture.md).

---

## Technology Stack

| Layer | Technology |
| :--- | :--- |
| **Frontend** | Next.js 16 (App Router), React 19, TypeScript 5, Tailwind CSS 4, shadcn/ui (`@base-ui/react`), Lucide icons, Sonner |
| **Backend** | Python 3.12, FastAPI, Pydantic v2, `pydantic-settings`, Uvicorn |
| **Database** | SQLite (WAL mode, `foreign_keys=ON`, `busy_timeout=5000`), SQLAlchemy 2.0 Async (`aiosqlite`), Alembic |
| **Vector Store & Embeddings** | ChromaDB (persistent local storage), FastEmbed + ONNX Runtime (`BAAI/bge-small-en-v1.5`, zero PyTorch dependency) |
| **Document Parsing** | PyMuPDF (`pymupdf`) for PDF, `python-docx` for DOCX, UTF-8 text loader for TXT |
| **LLM Integration** | OpenAI-compatible `AsyncOpenAI` client configured via `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` |
| **Auth & Security** | `pwdlib[argon2]` (Argon2id), `PyJWT` (HS256), double-submit CSRF cookies, sliding-window login rate limiter |
| **Quality & Testing** | Pytest + pytest-asyncio + HTTPX, Ruff, Mypy, TypeScript (`tsc --noEmit`), ESLint, Playwright |

---

## Supported Roles and Permissions

Permissions are derived exclusively from the authenticated user's database record on the backend (never from client-supplied headers or fields):

| Role | AI Assistant & Chat History | Knowledge Base (Admin CRUD) | Support Tickets | Manager Overview | Settings |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Employee** (`employee`) | Employee-scoped docs | — | — | — | Yes |
| **Support Agent** (`support_agent`) | Employee + Support docs | — | Read, Create, Update, Self-assign/release, AI Summary & Q&A | — | Yes |
| **Manager** (`manager`) | Employee + Support + Manager docs | — | Full access including staff assignment/reassignment | Yes | Yes |
| **Administrator** (`admin`) | All authorized document tiers | Upload, list, role ACLs, safe delete | Full access including staff assignment/reassignment | Yes | Yes |

- **Conversation Ownership:** Every user can read, message, and delete **only their own** conversations. Cross-user access returns `404` even for Administrators.
- **Document Retrieval Isolation:** ChromaDB filters chunks by `role_<user_role> == True` inside the vector query before results are returned to the application or LLM.

---

## RAG Workflow Summary

1. **Ingestion:** Admin uploads a `PDF`, `DOCX`, or `TXT` file (streamed with 10 MB cap, magic-byte validation, SHA-256 deduplication, randomized storage filename).
2. **Extraction & Chunking:** Text is extracted with page/section provenance (`Page N`, `Table N`, heading/paragraph), normalized, and split into overlapping chunks (`RAG_CHUNK_SIZE=1600`, `RAG_CHUNK_OVERLAP=200`).
3. **Embedding & Storage:** Chunks are embedded locally with `BAAI/bge-small-en-v1.5` (ONNX Runtime, cached in `data/model_cache/`) and upserted into ChromaDB with scalar boolean `role_*` metadata flags.
4. **Role-Filtered Retrieval:** User queries are embedded and searched in ChromaDB with `where={"role_<role>": True}` (`top_k=5`), then filtered by cosine similarity threshold (`RAG_RELEVANCE_THRESHOLD=0.58`).
5. **Grounded Generation & Abstention:** Retrieved excerpts are wrapped in delimiter-escaped `<source_document>` tags (defending against indirect prompt injection). If no chunks pass the threshold or the model replies with `INSUFFICIENT_EVIDENCE:`, Nexus AI abstains cleanly with zero citations.
6. **Citation Provenance Validation:** `citation_builder.py` deterministically validates that every `[n]` marker in the answer maps to a chunk retrieved for that request (`1..len(chunks)`), stripping any out-of-range index and returning structured source metadata.

---

## AI Assistant & Support Ticket Capabilities

- **AI Assistant (`/`):** Multi-turn chat persisted in SQLite (`conversations`, `messages`), bounded recent history (last 6 messages), atomic turn persistence (failed LLM calls leave zero empty conversations or orphaned messages), clickable citation chips opening `SourcePreviewSheet`, and copy response action.
- **Support Tickets (`/tickets`):** Clearly labeled synthetic demonstration dataset (`NX-101`–`NX-110`), pagination, debounced search, status/priority filters, New Ticket dialog, inline lifecycle controls, persisted **AI Ticket Summary**, and **Ask AI About Ticket** scoped strictly to the selected ticket record.
- **Manager Overview (`/overview`):** Live KPIs, Status and Priority distribution bar charts, Team Workload table, Active High & Urgent Queue, and Recent Ticket Activity with direct links to `/tickets?ticket=<id>`.

---

## Screenshots

No committed screenshot images are stored in this repository yet (Playwright verification captures are kept out of Git in `.playwright-mcp/`). To showcase the UI on GitHub, capture and add PNG screenshots under `docs/screenshots/` and link them here:

- `docs/screenshots/login.png` — Sign-in screen with development demo account quick-fill
- `docs/screenshots/ai-assistant.png` — Grounded AI response with clickable citation chips and source preview drawer
- `docs/screenshots/knowledge-base.png` — Admin Knowledge Base document list, role visibility badges, and upload modal
- `docs/screenshots/support-tickets.png` — Support Tickets two-pane queue, inspector, AI ticket summary, and ticket Q&A
- `docs/screenshots/manager-overview.png` — Manager Overview live SQLite KPI cards, distribution charts, and team workload

---

## Prerequisites

- **Python:** `3.12` (`>=3.12,<3.13`, verified on `3.12.16`)
- **Node.js:** `20+` and `npm` (verified on Node `24`)
- **LLM API Key:** A free-tier Google AI Studio (Gemini) API key, Groq API key, or any OpenAI-compatible API endpoint

---

## Installation & Setup

### 1. Clone the repository

```bash
git clone <your-repo-url> nexus-ai
cd nexus-ai
```

### 2. Configure environment variables

Copy `.env.example` to `.env` in the repository root and set your `LLM_API_KEY` (and matching `LLM_BASE_URL` / `LLM_MODEL`):

```powershell
Copy-Item .env.example .env
```

Example Gemini configuration (Google AI Studio OpenAI-compatible endpoint):

```dotenv
APP_ENV=development
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
LLM_API_KEY=your-actual-gemini-api-key
LLM_MODEL=gemini-3.5-flash-lite
```

> **Security note:** Never commit `.env` or real API keys to Git. `.env` is already listed in `.gitignore`.

### 3. Backend setup (Python 3.12)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\pip.exe install -r requirements.txt
```

*(On macOS/Linux, replace `.\.venv\Scripts\...` with `./.venv/bin/...`.)*

### 4. Database migrations, embedding warmup, and demo seeding

Run from `backend/`:

```powershell
# 1. Apply SQLite schema migrations
.\.venv\Scripts\alembic.exe upgrade head

# 2. Pre-download the ONNX embedding model (~64 MB) into data/model_cache/ (recommended)
.\.venv\python.exe -m app.rag.warmup

# 3. Seed development-only demo accounts (idempotent; blocked outside development/test)
.\.venv\python.exe -m app.db.seed

# 4. Seed synthetic demonstration company policy documents into SQLite & ChromaDB
.\.venv\python.exe -m app.db.seed_sample_docs

# 5. Seed synthetic demonstration support tickets into SQLite
.\.venv\python.exe -m app.db.seed_sample_tickets
```

> **First-run embedding note:** If you skip `python -m app.rag.warmup`, FastEmbed downloads `BAAI/bge-small-en-v1.5` into `data/model_cache/` on the first AI query (which may take 1–2 minutes depending on network speed). Running warmup once up front keeps subsequent queries fast.

### 5. Frontend setup

```powershell
cd ..\frontend
npm install
```

---

## Running Locally

Start the backend and frontend in two separate terminals:

```powershell
# Terminal 1 — FastAPI backend (http://127.0.0.1:8000)
cd backend
.\.venv\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — Next.js frontend (http://127.0.0.1:3000)
cd frontend
npm run dev
```

Open **http://127.0.0.1:3000** in your browser. Next.js automatically proxies `/api/v1/*` and `/health/*` requests to `http://127.0.0.1:8000`.

---

## Development Demo Accounts

Seeded by `python -m app.db.seed`. These accounts are **strictly for local development and testing** — seeding fails closed outside `APP_ENV=development` or `APP_ENV=test`, and these credentials must **never** be used in production.

All four accounts share the password set by `DEMO_SEED_PASSWORD` in `.env` (default template value in `.env.example`: `NexusDemo!2026`):

| Role | Email | Authorized Workspaces |
| :--- | :--- | :--- |
| **Employee** | `employee@nexusai.dev` | AI Assistant, Settings |
| **Support Agent** | `support@nexusai.dev` | AI Assistant, Support Tickets, Settings |
| **Manager** | `manager@nexusai.dev` | AI Assistant, Support Tickets, Manager Overview, Settings |
| **Administrator** | `admin@nexusai.dev` | AI Assistant, Knowledge Base, Support Tickets, Manager Overview, Settings |

---

## Running Tests & Quality Checks

```powershell
# Backend tests, lint, and static type checking (from backend/)
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\mypy.exe app
.\.venv\Scripts\pytest.exe -v

# Frontend type check, lint, and production build (from frontend/)
npm run typecheck
npm run lint
npm run build
```

---

## Documentation Index

- **[docs/architecture.md](docs/architecture.md)** — System architecture, Mermaid diagrams, data models, RAG pipeline, RBAC, and dashboard aggregation design.
- **[docs/api.md](docs/api.md)** — Complete REST API reference verified against FastAPI routes and Pydantic schemas.
- **[docs/development.md](docs/development.md)** — Environment setup, migrations, ChromaDB & model cache details, seeding, testing, and troubleshooting.

---

## Known Limitations

- **Single-Instance MVP Storage:** Uses local SQLite (WAL mode) and local persistent ChromaDB; not designed for multi-worker horizontal scaling without migrating to a shared RDBMS and distributed vector store.
- **Stateless JWT Revocation:** Logging out clears browser cookies and inactive users are blocked per request, but an unexpired JWT extracted before logout remains valid until expiration (`60` min default) because no server-side token denylist/Redis store is used.
- **Process-Local Rate Limiter:** `LoginRateLimiter` stores sliding-window attempt timestamps in memory and resets on backend restart.
- **Citation Provenance vs. Semantic Verification:** Citation validation deterministically confirms that `[n]` indices map to chunks retrieved for that request; it does not run a secondary NLI/entailment check to prove every generated sentence is semantically entailed.
- **No Dedicated `resolved_at` Timestamp:** Manager Overview reports exact status, priority, and team workload counts rather than approximating resolution duration from `updated_at` (which updates on edits and AI summaries).
- **Non-Streaming Responses & Light Theme Only:** Chat responses return as complete JSON turns once RAG generation finishes, and the UI ships with one cohesive light enterprise theme.
- **Synthetic Demonstration Datasets:** Sample company policies and support tickets are synthetic demo records with no external HRMS, CRM, or email integrations.

---

## Future Improvements

- Streaming AI responses via Server-Sent Events (SSE) for lower perceived latency.
- Optional hybrid retrieval (BM25 + dense vector search with Reciprocal Rank Fusion) and query rewriting for complex multi-turn follow-ups, backed by an automated retrieval evaluation harness.
- Dedicated `resolved_at` timestamp and ticket activity/comment audit trail for accurate SLA & MTTR analytics.
- PostgreSQL + `pgvector` and Redis-backed rate limiting / JWT revocation for multi-instance production deployments.
- SSO/OIDC enterprise identity provider integration and dark theme support.
