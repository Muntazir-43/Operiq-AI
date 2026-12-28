# Operiq AI — System Architecture

The opt-in [Agent pilot](agent.md) runs inside the existing FastAPI process. It uses bounded LangChain orchestration over the current retriever and ticket services. Agent state and evidence live only for the request. The existing conversation and direct RAG paths remain independent.

This document describes the **actual implemented architecture** of the Operiq AI MVP. It reflects the current codebase in `frontend/` and `backend/` and distinguishes implemented behavior from out-of-scope future enhancements.

---

## 1. High-Level System Architecture

```mermaid
flowchart LR
    User["User Browser\n(Desktop / Tablet / Mobile)"]
    Next["Next.js 16 App Router\n(Frontend :3000)\nRewrites /api/v1/* & /health/*"]
    FastAPI["FastAPI Backend (:8000)\nAuth, RBAC, CSRF, Rate Limit"]
    SQLite[("SQLite (WAL)\ndata/nexus.db\nUsers, Docs, Chats, Tickets")]
    Files[("Local File Store\ndata/documents/")]
    FastEmbed["FastEmbed ONNX\nBAAI/bge-small-en-v1.5\ndata/model_cache/"]
    Chroma[("ChromaDB Persistent\ndata/chroma_db/\nCosine HNSW + role_* ACLs")]
    LLM["OpenAI-Compatible LLM API\n(Google AI Studio Gemini / Groq)"]

    User <-->|"HTTPS / HTTP\nHttpOnly JWT + CSRF"| Next
    Next <-->|"Local Proxy\n(180s proxyTimeout)"| FastAPI
    FastAPI <--> SQLite
    FastAPI <--> Files
    FastAPI --> FastEmbed
    FastEmbed --> Chroma
    FastAPI <--> Chroma
    FastAPI <-->|"AsyncOpenAI SDK"| LLM
```

---

## 2. Frontend Architecture (`frontend/src/`)

The frontend is a **Next.js 16 App Router** TypeScript application using Tailwind CSS v4 and customized `shadcn/ui` (`@base-ui/react`) primitives.

### Route Organization

- `src/app/(auth)/login/page.tsx` — Standalone sign-in screen with client validation, password visibility toggle, and local test account email prefill.
- `src/app/(dashboard)/layout.tsx` — Authenticated shell wrapping all workspace routes in `AppShell` and `RoleRouteGuard`:
  - `/` (`page.tsx`) — **AI Knowledge Assistant** (primary landing workspace, URL-synced via `/?c=<conversation_id>`).
  - `/knowledge-base` — **Knowledge Base Management** (Administrator only).
  - `/tickets` — **Support Tickets** two-pane queue + inspector (`Support Agent`, `Manager`, `Administrator`; supports deep-link `/?ticket=<ticket_id>`).
  - `/overview` — **Manager Overview** live operational dashboard (`Manager`, `Administrator`).
  - `/settings` — Account details, role capability summary, and live backend health/readiness telemetry.

### State Providers & API Client

- `components/providers/auth-context.tsx` (`AuthProvider`) — Hydrates session state on load via `GET /api/v1/auth/me`. Authentication tokens are **never** stored in `localStorage` or `sessionStorage`.
- `components/providers/conversations-context.tsx` (`ConversationsProvider`) — User-scoped sidebar conversation list synced with `AuthProvider`.
- `components/providers/workspace-ui-context.tsx` — Desktop sidebar collapse state and mobile/tablet slide-over navigation drawer state (`lg:` breakpoint at `1024px`).
- `lib/api.ts` — Centralized `fetch` wrapper using `credentials: "include"`, automatic `X-CSRF-Token` header attachment from the `nexus_csrf_token` cookie on `POST`/`PUT`/`PATCH`/`DELETE`, and typed `ApiClientError` parsing of backend error envelopes.
- `next.config.ts` — Proxies `/api/v1/:path*` and `/health/:path*` to `BACKEND_API_URL` (`http://127.0.0.1:8000`) with `experimental.proxyTimeout: 180_000` ms so first-run cold embedding downloads complete without proxy disconnects.

### Shared Reusable Components

- `components/layout/`: `app-shell.tsx`, `app-sidebar.tsx`, `role-route-guard.tsx`
- `components/chat/`: `message-bubble.tsx`, `citation-chip.tsx`, `source-preview-sheet.tsx`
- `components/tickets/`: `create-ticket-dialog.tsx`, `ticket-inspector.tsx`
- `components/common/`: `brand-mark.tsx`, `page-header.tsx`, `status-badge.tsx`, `empty-state.tsx`, `error-state.tsx`, `loading-skeletons.tsx`, `confirm-dialog.tsx`

---

## 3. Backend Architecture (`backend/app/`)

The backend follows a modular layered FastAPI architecture created via the `create_app()` factory in `app/main.py`:

- **Middleware & Lifespan (`app/main.py`):**
  - `RequestIdLoggingMiddleware` (pure ASGI) assigns `X-Request-ID`, logs request latency/status, and injects `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: strict-origin-when-cross-origin`.
  - `CORSMiddleware` enforces an explicit origin allow-list (`CORS_ORIGINS`) with `allow_credentials=True`.
  - Lifespan initializes the async SQLAlchemy engine, `LoginRateLimiter`, `FastEmbedService` (backed by `data/model_cache/`), `ChromaVectorStore`, and `OpenAICompatibleLLMService`, closing HTTP clients and DB pools cleanly on shutdown.
- **API Routers (`app/api/`):** Thin HTTP route handlers validating inputs via Pydantic v2 schemas and delegating business logic to services:
  - `health.py`, `v1/router.py`, `v1/auth.py`, `v1/conversations.py`, `v1/documents.py`, `v1/rag.py`, `v1/tickets.py`, `v1/overview.py`.
- **Dependencies (`app/api/deps.py`):** Shared `Annotated` dependencies (`DbSession`, `SettingsDep`, `CurrentUser`, `CsrfProtected`, `require_roles(...)`, `EmbedderDep`, `VectorStoreDep`, `LlmProviderDep`, `RagPipelineDep`).
- **Services (`app/services/`):**
  - `auth_service.py` — Credential verification (Argon2id) and active-user checks.
  - `conversation_service.py` — Strictly owner-scoped CRUD and atomic RAG turn persistence.
  - `document_service.py` — Streaming upload validation, ingestion orchestration, and safe multi-step deletion.
  - `ticket_service.py` — Search/pagination, collision-safe `NX-1xx` creation, status transition validation, role-based assignment rules, and AI ticket summarization/Q&A.
  - `overview_service.py` — Live SQLite operational metric queries.
- **Error Handling (`app/core/errors.py`):** Centralized handlers map domain exceptions (`AppError`, `AuthenticationError`, `AuthorizationError`, `NotFoundError`, `ConflictError`, `RateLimitError`, `ExternalServiceError`) and FastAPI/Starlette exceptions to a uniform JSON error envelope containing `code`, `message`, and `request_id`. `422` validation details strip raw `input` and `ctx` values so passwords are never echoed back; unhandled `500` errors never leak stack traces.

---

## 4. Authentication, CSRF, and Authorization Flow

```mermaid
sequenceDiagram
    participant Browser
    participant API as FastAPI (/api/v1)
    participant DB as SQLite

    Browser->>API: GET /api/v1/auth/csrf
    API-->>Browser: Set-Cookie: nexus_csrf_token (host-only) + JSON csrf_token
    Browser->>API: POST /api/v1/auth/login (email, password, X-CSRF-Token)
    API->>API: Verify Origin + double-submit CSRF + LoginRateLimiter
    API->>DB: Lookup user & verify Argon2id hash + is_active
    API-->>Browser: Set-Cookie: nexus_access_token (HttpOnly JWT, SameSite=Lax)<br/>Rotate nexus_csrf_token
    Browser->>API: Protected Mutation (Cookie + X-CSRF-Token)
    API->>API: Verify Origin + CSRF + Decode JWT (exp/iss/aud)
    API->>DB: Reload active user & enforce require_roles(...)
    API-->>Browser: 200 / 201 JSON Response
```

- **JWT Validation (`app/core/security.py`):** HS256 tokens carry `sub` (user ID), `role`, `iss`, `aud`, `iat`, and `exp`. In `APP_ENV=production`, startup refuses weak or placeholder `JWT_SECRET_KEY` values (`< 32` chars, `dev-only-*`, or `change-me-*`) and forces `Secure=True` on auth and CSRF cookies.
- **Login Rate Limiting (`app/core/rate_limit.py`):** In-memory sliding window keyed by client IP and normalized email (`5` failed attempts per `60s` triggers a `120s` cooldown with HTTP `429` and `Retry-After` header).
- **Authoritative Backend RBAC:** Every protected route validates `current_user.role` directly from SQLite via `require_roles(...)`. Conversation ownership queries always include `Conversation.user_id == current_user.id`.

---

## 5. Database Models & Relationships (`backend/app/models/`)

SQLite runs with `PRAGMA foreign_keys=ON`, `PRAGMA journal_mode=WAL`, and `PRAGMA busy_timeout=5000`. Schema evolution is managed with Alembic (`backend/alembic/versions/d523b91ea8b9_initial_schema.py`).

```mermaid
erDiagram
    USERS ||--o{ CONVERSATIONS : owns
    CONVERSATIONS ||--o{ MESSAGES : contains
    USERS ||--o{ DOCUMENTS : uploads
    USERS ||--o{ TICKETS : assigned_to

    USERS {
        string id PK
        string email UK
        string full_name
        string password_hash
        string role
        boolean is_active
        datetime created_at
        datetime updated_at
    }

    CONVERSATIONS {
        string id PK
        string user_id FK
        string title
        datetime created_at
        datetime updated_at
    }

    MESSAGES {
        string id PK
        string conversation_id FK
        string role
        text content
        json citations_json
        json source_document_ids
        boolean abstained
        datetime created_at
    }

    DOCUMENTS {
        string id PK
        string title
        string original_filename
        string stored_filename UK
        string file_type
        int file_size_bytes
        string content_hash UK
        json allowed_roles
        string status
        int chunk_count
        text error_message
        string uploaded_by_id FK
        datetime created_at
        datetime updated_at
    }

    TICKETS {
        string id PK
        string ticket_key UK
        string title
        text description
        string status
        string priority
        string category
        string requester_name
        string assignee_id FK
        text ai_summary
        datetime created_at
        datetime updated_at
    }
```

- **Integrity Constraints:** Database `CHECK` constraints enforce valid enums for `users.role`, `documents.file_type`, `documents.status`, `messages.role`, `tickets.status`, `tickets.priority`, and `tickets.category`, plus non-negative file sizes and chunk counts.
- **Deletion Behavior:** Deleting a `User` cascades to `conversations` (and `messages`) while setting `documents.uploaded_by_id` and `tickets.assignee_id` to `NULL` (`ON DELETE SET NULL`).
- **Concurrent Ticket Key Safety:** `tickets.ticket_key` has a `UNIQUE` index; `ticket_service.create_ticket()` retries up to 5 times on `IntegrityError` collisions with transaction rollback before returning `409 Conflict`.

---

## 6. RAG Ingestion & Retrieval Pipeline (`backend/app/rag/`)

### Ingestion Flow

1. **Streaming Validation (`services/document_service.py`):** Streams uploads in chunks enforcing the 10 MB limit during upload (not after buffering), validates file extensions and magic bytes/ZIP structure (`PDF`, `DOCX`, `TXT`), rejects path traversal, stores files under randomized UUID names in `data/documents/`, and computes SHA-256 hashes to reject duplicates (`409 Conflict`).
2. **Extraction (`rag/document_loader.py`):** Extracts text with provenance using PyMuPDF (`Page N`), `python-docx` (headings/paragraphs/`Table N`), and UTF-8 text decoding.
3. **Cleaning & Chunking (`rag/text_processor.py`, `rag/chunking.py`):** Normalizes whitespace and splits sections into overlapping chunks (`RAG_CHUNK_SIZE=1600`, `RAG_CHUNK_OVERLAP=200`) carrying `document_id`, `document_title`, `page_or_section`, `chunk_index`, and `allowed_roles`.
4. **Embeddings & Vector Upsert (`rag/embedding_service.py`, `rag/vector_store.py`):** Lazy-loaded `FastEmbedService` runs `BAAI/bge-small-en-v1.5` (384-dim ONNX Runtime, cached in `data/model_cache/`). `ChromaVectorStore` stores chunks in the `nexus_knowledge_chunks` cosine collection with scalar boolean role flags (`role_employee`, `role_support_agent`, `role_manager`, `role_admin`).
5. **Status Lifecycle & Safe Deletion:** Documents start as `processing` and transition to `indexed` only after ChromaDB upsert succeeds (or `failed` with `error_message` if extraction/indexing fails). Deletion transitions a record to `deleting`, cleans ChromaDB vectors and the local file, and marks `delete_failed` if any step fails so administrators can safely retry without leaving silent orphans.

### Retrieval, Grounding & Citation Validation Flow

```mermaid
flowchart TD
    Q["Authenticated User Question\n(Role from SQLite session)"]
    Embed["FastEmbed Query Vector\n(BAAI/bge-small-en-v1.5)"]
    Search["ChromaDB Cosine Query\nwhere: role_<user_role> == True\ntop_k = 5"]
    Gate{"Any relevant chunk with\ncurrent SQLite access?"}
    AbstainNoEvidence["Return Abstention\n(abstained=true, citations=[])"]
    Prompt["Build Delimiter-Escaped Prompt\n<source_document> + optional\n<conversation_history> (last 6)"]
    LLMCall["OpenAICompatibleLLMService\n(Gemini / Groq via .env)"]
    CheckRefusal{"Model abstained or\nsource access changed?"}
    AbstainLLM["Return Standard Abstention\n(abstained=true, citations=[])"]
    Cite["Validate single and grouped references\nAbstain if none resolve"]
    Persist["Atomic SQLite Commit\n(Conversation + User & Assistant Messages)"]

    Q --> Embed --> Search --> Gate
    Gate -- No --> AbstainNoEvidence --> Persist
    Gate -- Yes --> Prompt --> LLMCall --> CheckRefusal
    CheckRefusal -- Yes --> AbstainLLM --> Persist
    CheckRefusal -- No --> Cite --> Persist
```

- **Prompt Injection Defense (`rag/prompt_templates.py`):** System rules designate `<source_document>` and `<conversation_history>` blocks as untrusted reference data; closing delimiter tags inside documents or chat history are HTML-escaped before prompt assembly.
- **Atomic Persistence (`services/conversation_service.py`):** Read transactions are released (`await db.rollback()`) before awaiting external LLM calls, and new conversations/turns commit **only after** RAG succeeds — failed LLM calls never create empty conversations or orphaned user messages.
- **Saved-message access:** Knowledge records dependencies from all prompt sources and inherited history. Current access controls both transcript reads and history sent to the model. [Migration and legacy behavior](phase-4-security.md#upgrade-and-saved-knowledge-access)
- **Citation Validation Scope (`rag/citation_builder.py`):** Deterministically validates citation **reference provenance** against the chunks retrieved in the current request and strips fabricated out-of-range `[n]` indices. It does not perform secondary semantic entailment verification.

---

## 7. LLM Abstraction (`backend/app/rag/llm_service.py`)

`OpenAICompatibleLLMService` wraps the official `openai.AsyncOpenAI` client and is completely provider-agnostic via environment variables:

- `LLM_BASE_URL` (e.g., `https://generativelanguage.googleapis.com/v1beta/openai/` for Gemini or `https://api.groq.com/openai/v1` for Groq)
- `LLM_API_KEY` (`SecretStr`, never logged or serialized)
- `LLM_MODEL` (e.g., `gemini-3.5-flash-lite`)
- `LLM_TIMEOUT_SECONDS` (`30.0`) and `LLM_TEMPERATURE` (`0.1`)

Provider timeouts, connection errors, rate limits, and API errors are caught and converted to safe `502 ExternalServiceError` responses without leaking credentials or raw SDK stack traces.

---

## 8. Support Ticket AI & Manager Dashboard

### Support Ticket AI Workflow (`app/services/ticket_service.py`)

- **AI Summary (`POST /api/v1/tickets/{id}/summarize`):** Serializes only the authorized ticket's fields into an XML-delimited `<ticket_record>` block (escaping embedded `</ticket_record>` tags), releases the SQLite read transaction, invokes `LLMProvider.generate()`, persists `ai_summary`, and updates `updated_at`.
- **Ticket Q&A (`POST /api/v1/tickets/{id}/ask`):** Answers a targeted question strictly from that single ticket's escaped `<ticket_record>` block, preventing cross-ticket leakage and instructing the model to state when the ticket lacks the requested information.

### Manager Overview Aggregations (`app/services/overview_service.py`)

`GET /api/v1/overview/metrics?days=<optional>` computes all values directly from live SQLite queries:

- Status counts (`GROUP BY Ticket.status`), Priority counts (`GROUP BY Ticket.priority`), and Staff Workload (`GROUP BY Ticket.assignee_id, Ticket.status`, also deriving `unassigned_tickets`).
- Active High & Urgent Queue (up to 5 `open`/`in_progress` urgent/high tickets ordered by urgency then `updated_at DESC`) and Recent Activity (up to 5 most recently updated tickets).
- Global `indexed_documents` count (`Document.status == 'indexed'`).
- When `days` is provided, all ticket metrics, distributions, workload rows, and queues filter by `Ticket.created_at >= now - timedelta(days=days)`.
