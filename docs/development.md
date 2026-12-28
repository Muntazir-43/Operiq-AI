# Operiq AI — Development & Setup Guide

This guide covers local environment setup, configuration, migrations, embedding warmup, sample data, testing, and troubleshooting for Operiq AI.

---

## 1. Prerequisites & Supported Versions

- **Python:** `3.12` (`requires-python = ">=3.12,<3.13"` in `backend/pyproject.toml`; verified on Python `3.12.16`).
- **Node.js:** `20+` with `npm` (verified on Node `24`).
- **Git:** For version control.
- **LLM API Key:** An API key for an OpenAI-compatible provider (e.g., Google AI Studio / Gemini free tier, or Groq).

---

## 2. Repository Structure

```text
repository/
├── backend/
│   ├── alembic/                 # Alembic migration environment & versions
│   ├── app/
│   │   ├── api/                 # Health + v1 REST routers & dependencies
│   │   ├── core/                # Settings, security (JWT/Argon2/CSRF), errors, logging, rate limiter
│   │   ├── db/                  # Async engine, Base, idempotent dev seeders
│   │   ├── models/              # SQLAlchemy 2.0 ORM models & enums
│   │   ├── rag/                 # Loader, processor, chunker, FastEmbed, ChromaDB, LLM, citations, warmup
│   │   ├── schemas/             # Pydantic v2 request/response schemas
│   │   └── services/            # Business logic (auth, conversations, documents, tickets, overview)
│   ├── tests/                   # Pytest + HTTPX automated test suite (44 tests)
│   ├── alembic.ini
│   ├── pyproject.toml
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── app/                 # Next.js App Router pages ((auth)/login, (dashboard)/*)
│   │   ├── components/          # Layout, chat, tickets, common, providers, shadcn/ui
│   │   ├── lib/                 # API client, RBAC helpers, utils
│   │   └── types/               # TypeScript domain, auth, and system interfaces
│   ├── next.config.ts           # API proxy rewrites + 180s proxyTimeout
│   └── package.json
├── data/
│   ├── documents/               # Uploaded files (gitignored except .gitkeep)
│   ├── chroma_db/               # Persistent ChromaDB vector store (gitignored except .gitkeep)
│   ├── model_cache/             # Persistent FastEmbed ONNX cache (gitignored except .gitkeep)
│   └── sample_docs/             # Fictional company policies
├── docs/
│   ├── architecture.md
│   ├── api.md
│   └── development.md
├── .env.example
├── .gitignore
└── README.md
```

---

## 3. Environment Configuration (`.env`)

`backend/app/core/config.py` loads environment variables from `<repo-root>/.env` (and falls back to `backend/.env` if present). Keep a single `.env` file in the repository root to avoid conflicting overrides.

```powershell
Copy-Item .env.example .env
```

### Key Environment Variables

| Variable | Default (`config.py` / `.env.example`) | Purpose |
| :--- | :--- | :--- |
| `APP_ENV` | `development` | One of `development`, `test`, `production`. Sample seeders fail closed outside `development`/`test`. |
| `JWT_SECRET_KEY` | dev placeholder | HS256 signing key. **Must be >=32 random characters in `production`** (startup refuses `dev-only-*` and `change-me-*`). |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | `60` | Session JWT TTL (`5..1440` min). |
| `COOKIE_SECURE` | `false` | Automatically forced `true` when `APP_ENV=production`. |
| `CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | Comma-separated trusted origin allow-list for CORS and CSRF Origin validation. |
| `DEMO_SEED_PASSWORD` | Empty | Choose a new local-only password (12–128 characters) before creating or updating sample accounts. |
| `DATABASE_URL` | `sqlite+aiosqlite:///.../data/nexus.db` | Async SQLite connection string. |
| `UPLOAD_DIR` | `../data/documents` | Directory for validated randomized document uploads. |
| `CHROMA_PERSIST_DIR` | `../data/chroma_db` | Persistent ChromaDB storage directory. |
| `MAX_UPLOAD_SIZE_MB` | `10` | Streaming upload cap (`1..50` MB). |
| `LLM_BASE_URL` | `https://generativelanguage.googleapis.com/v1beta/openai/` (`.env.example`) | OpenAI-compatible provider base URL (Gemini, Groq, etc.). |
| `LLM_API_KEY` | *(empty — set in `.env`)* | Provider API key (`SecretStr`, never logged or committed). |
| `LLM_MODEL` | `gemini-3.5-flash-lite` (`.env.example`) | Active chat completion model supported by your API key. |
| `LLM_TIMEOUT_SECONDS` | `30.0` | HTTP timeout per LLM completion call. |
| `LLM_TEMPERATURE` | `0.1` | Low temperature for factual grounded answers. |
| `EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | FastEmbed ONNX embedding model (384 dimensions). |
| `EMBEDDING_CACHE_DIR` | `../data/model_cache` | Persistent local cache directory for downloaded ONNX model weights. |
| `RAG_CHUNK_SIZE` | `1600` | Target chunk size in characters. |
| `RAG_CHUNK_OVERLAP` | `200` | Overlap between consecutive chunks in characters. |
| `RAG_TOP_K` | `5` | Maximum role-filtered chunks retrieved per query. |
| `RAG_RELEVANCE_THRESHOLD` | `0.58` | Minimum cosine similarity required before abstaining. |
| `BACKEND_API_URL` | `http://127.0.0.1:8000` | Destination backend URL used by Next.js `rewrites()` in `frontend/next.config.ts`. |

> **Never commit `.env` or paste real keys/secrets into code, logs, or pull requests.**

---

## 4. Backend Setup (Python 3.12)

Create an isolated Python 3.12 virtual environment inside `backend/.venv` and install pinned dependencies (ONNX Runtime via FastEmbed — no PyTorch required):

The pinned requirements include the LangChain runtime and OpenAI-compatible adapter. The [Agent pilot guide](agent.md) describes the disabled-by-default feature, its fictional data scope, and a live Gemini smoke test.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\pip.exe install -r requirements.txt
```

*(Alternatively, install editable with dev tools: `.\.venv\Scripts\pip.exe install -e ".[dev]"`.)*

### SQLite & Alembic Migrations

Apply the schema to the configured SQLite database before sending traffic to the backend:

```powershell
cd backend
.\.venv\Scripts\alembic.exe upgrade head
```

`/health/ready` reports SQLite as `error` and returns `503` when a required table or column is missing. The readiness probe reads the schema through the mapped tables. Run Alembic separately to create or update it. `/health/live` remains a process check.

Check current revision:

```powershell
.\.venv\Scripts\alembic.exe current
```

---

## 5. Embedding Model Cache & Recommended Warmup

Operiq AI uses **FastEmbed (`BAAI/bge-small-en-v1.5`, ~64 MB ONNX weights)** cached persistently inside `data/model_cache/`.

On a brand-new installation, the model files must be downloaded from HuggingFace once. To avoid waiting 1–2 minutes on the very first AI chat request, run the warmup command before starting the backend:

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.rag.warmup
```

Expected output once cached:

```text
Embedding model ready (dim=384, elapsed=1.01s, cache=...\data\model_cache).
```

If you skip warmup, the first AI request still works automatically (`frontend/next.config.ts` configures `experimental.proxyTimeout: 180_000` ms), downloads the weights into `data/model_cache/`, and subsequent restarts reuse the local cache without re-downloading.

---

## 6. Seeding Local Sample Data

All three seeders are **idempotent** (safe to re-run without creating duplicates or overwriting existing records) and **fail closed** unless `APP_ENV` is explicitly `development` or `test`.

Run from `backend/`:

```powershell
# 1. Seed 4 local test accounts (password from DEMO_SEED_PASSWORD)
.\.venv\Scripts\python.exe -m app.db.seed

# 2. Generate and index 7 fictional company policies into SQLite and ChromaDB
.\.venv\Scripts\python.exe -m app.db.seed_sample_docs

# 3. Seed 10 fictional support tickets (NX-101 through NX-110) into SQLite
.\.venv\Scripts\python.exe -m app.db.seed_sample_tickets
```

> **Development only:** Local test accounts and fictional records are for development and evaluation. Never run seeders or reuse `DEMO_SEED_PASSWORD` in production.

For a workspace with an older policy corpus, use the [isolated reseed workflow](evaluation.md#safe-reseed-and-reindex). The document seeder refuses to mix revisions with the same sample filenames.

### Upgrade existing sample accounts

Stop the local backend and back up the SQLite database. If it uses WAL mode, use
SQLite's backup facility or keep the database and its sidecars together. Confirm
that `DATABASE_URL` points at the intended local database. Set a new, different
`DEMO_SEED_PASSWORD` in the local environment.

Run this read-only preview from `backend/`:

```sh
python -m app.db.seed --upgrade-sample-accounts
```

After reviewing the database path and the exact renames, run:

```sh
python -m app.db.seed --upgrade-sample-accounts --apply
```

Type `UPDATE SAMPLE ACCOUNTS` at the prompt, then enter the old shared sample password
at the hidden prompt. The update checks the expected sample addresses, names, roles,
and existing password hashes. A collision or mismatched identity stops the operation.
The update changes the email and password in place. User IDs, conversations, ticket
assignments, and uploads keep their existing links. Previously issued sessions
continue to expire on their usual schedule. After signing out, sign in with the
new address and password. An existing local database can continue using its old
logins until you choose to apply the update.

The revised manager policy uses an Operiq-branded fictional bridge code. Existing
indexed copies retain their original policy text and remain eligible for the same
Agent roles. Use a new isolated sample workspace to try the revised fixture while
keeping those existing indexes and conversations.

---

## 7. Frontend Setup & Running Both Servers

Install frontend dependencies:

```powershell
cd frontend
npm ci
```

`npm ci` installs from the committed lockfile, including the development dependencies needed to compile the frontend. A fresh install requires registry access or a populated npm cache. The production build also needs access to Google Fonts to fetch Inter and JetBrains Mono.

Start backend and frontend in separate terminals:

```powershell
# Terminal 1 — FastAPI backend (http://127.0.0.1:8000)
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — Next.js development server (http://127.0.0.1:3000)
cd frontend
npm run dev
```

For a production frontend build locally:

```powershell
cd frontend
npm run build
npm run start -- -H 127.0.0.1 -p 3000
```

Verify health probes:

- Backend liveness: `http://127.0.0.1:8000/health/live`
- Backend readiness (SQLite + ChromaDB): `http://127.0.0.1:8000/health/ready`
- Frontend application: `http://127.0.0.1:3000`

---

## 8. Running Tests, Linting & Type Checks

### Backend (`backend/`)

```powershell
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\mypy.exe app
.\.venv\Scripts\pytest.exe -v
```

### Frontend (`frontend/`)

```powershell
npm run typecheck
npm run lint
npm run build
```

---

## 9. Troubleshooting Common Issues

| Issue | Likely Cause | Fix |
| :--- | :--- | :--- |
| **`LLM provider API key is not configured` (502)** | `LLM_API_KEY` is missing or still starts with `your-` in `.env`. | Set a valid key in `<repo-root>/.env` and restart Uvicorn. Confirm via `GET /api/v1/system/status` (`llm_configured: true`). |
| **LLM returns `404` model not found** | Selected `LLM_MODEL` is deprecated or unavailable for your API key (e.g., `gemini-2.5-flash` on newer Google AI Studio keys). | Update `LLM_MODEL` in `.env` to a currently available model (e.g., `gemini-3.5-flash-lite`) and restart Uvicorn. |
| **Slow first AI query** | `data/model_cache/` is empty and FastEmbed is downloading ONNX weights from HuggingFace. | Run `python -m app.rag.warmup` once from `backend/` before starting Uvicorn. |
| **`403 Invalid or missing CSRF token`** | Direct API tool (`curl`/Postman) called a `POST`/`PATCH`/`DELETE` route without CSRF cookie + header, or `Origin` is outside `CORS_ORIGINS`. | First call `GET /api/v1/auth/csrf`, send the `nexus_csrf_token` cookie and matching `X-CSRF-Token` header, and use an origin listed in `CORS_ORIGINS`. |
| **`Refusing to run demo seeder`** | `APP_ENV` is set to `production` or an unsupported value. | Sample seeders fail closed outside `development` and `test`. |
| **`JWT_SECRET_KEY must be set...` on startup** | `APP_ENV=production` is active with a short or placeholder secret. | Generate a 32+ character secret (`python -c "import secrets; print(secrets.token_urlsafe(48))"`) and set `JWT_SECRET_KEY`. |
| **Need a clean local database and index** | Trying a different version of the fictional corpus or recovering from an incomplete seed. | Use the [isolated reseed workflow](evaluation.md#safe-reseed-and-reindex) with a new directory. Keep the existing database, uploads, and vectors. |
