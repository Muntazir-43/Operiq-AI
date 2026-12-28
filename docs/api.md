# Operiq AI — REST API Reference

The stateless [Agent pilot endpoint](agent.md#api-contract) is available under `/api/v1/agent/query` when enabled. The existing system status response includes an additive `agent_enabled` capability field.

Base URL (direct backend): `http://127.0.0.1:8000`
Frontend proxy base URL: `http://127.0.0.1:3000` (proxies `/api/v1/*` and `/health/*` to the backend).

Interactive OpenAPI documentation is available at `http://127.0.0.1:8000/docs` in `development` and `test` environments (disabled automatically when `APP_ENV=production`).

---

## Conventions

### Authentication & CSRF

- **Session Cookie:** Authenticated endpoints require the `nexus_access_token` HttpOnly JWT cookie set by `POST /api/v1/auth/login`.
- **CSRF Protection:** All state-changing endpoints marked **CSRF: Required** verify:
  1. The `Origin` / `Referer` header (if present) belongs to `CORS_ORIGINS`.
  2. The `X-CSRF-Token` request header matches the `nexus_csrf_token` host-only cookie (double-submit pattern).
- **Security Headers:** Every response includes `X-Request-ID`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: strict-origin-when-cross-origin`.

### Standard Error Envelope

All domain, HTTP, validation, and server errors return:

```json
{
  "error": {
    "code": "authorization_error",
    "message": "Insufficient permissions for this resource",
    "request_id": "a1b2c3d4e5f6"
  }
}
```

- `422 Unprocessable Content` responses include a sanitized `details` array (`loc`, `msg`, `type` only — raw user `input` is stripped so passwords/secrets are never echoed).
- `429 Too Many Requests` responses include a `Retry-After` header and `details.retry_after_seconds`.

---

## 1. Authentication

### `GET /api/v1/auth/csrf`

- **Purpose:** Issue a fresh host-only double-submit CSRF cookie (`nexus_csrf_token`).
- **Auth / Role:** Public.
- **CSRF:** Not required.
- **Response (`200 OK`):**
  ```json
  { "csrf_token": "<cryptographic-token>" }
  ```

### `POST /api/v1/auth/login`

- **Purpose:** Authenticate credentials with Argon2id, set HttpOnly JWT cookie (`nexus_access_token`), and rotate `nexus_csrf_token`. Enforces sliding-window rate limiting by client IP and email.
- **Auth / Role:** Public.
- **CSRF:** Required.
- **Request Body (`extra="forbid"`):**
  ```json
  {
    "email": "employee@operiq.example.com",
    "password": "<password>"
  }
  ```
- **Response (`200 OK`):**
  ```json
  {
    "user": {
      "id": "uuid",
      "email": "employee@operiq.example.com",
      "full_name": "Amina Employee",
      "role": "employee",
      "is_active": true,
      "allowed_modules": ["assistant", "settings"],
      "created_at": "2026-12-15T12:00:00Z"
    }
  }
  ```
- **Errors:** `401` (invalid email or password), `403` (missing/invalid CSRF, blocked Origin, or inactive account), `422` (validation error), `429` (rate limit cooldown with `Retry-After`).

### `POST /api/v1/auth/logout`

- **Purpose:** Clear `nexus_access_token` and `nexus_csrf_token` cookies.
- **Auth / Role:** Authenticated (any active role).
- **CSRF:** Required.
- **Response (`200 OK`):**
  ```json
  { "status": "logged_out" }
  ```
- **Errors:** `401`, `403`.

### `GET /api/v1/auth/me`

- **Purpose:** Hydrate the currently authenticated user's profile and permitted modules. Never exposes `password_hash`.
- **Auth / Role:** Authenticated (any active role).
- **CSRF:** Not required.
- **Response (`200 OK`):** Same `AuthSessionResponse` structure as `/login`.
- **Errors:** `401` (missing, invalid, or expired session), `403` (inactive account).

---

## 2. Conversations

All conversation endpoints are strictly scoped to `Conversation.user_id == current_user.id`. Accessing another user's conversation returns `404 Not Found` (even for Administrators).

### `GET /api/v1/conversations`

- **Purpose:** List conversations owned by the authenticated user, ordered by `updated_at DESC`.
- **Auth / Role:** Authenticated (any active role).
- **CSRF:** Not required.
- **Query Parameters:** `limit` (`1..100`, default `50`), `offset` (`>=0`, default `0`).
- **Response (`200 OK`):**
  ```json
  {
    "items": [
      {
        "id": "uuid",
        "title": "How many casual leave days are employees entitled to?",
        "created_at": "2026-12-15T19:25:39Z",
        "updated_at": "2026-12-15T19:26:50Z"
      }
    ],
    "total": 1
  }
  ```
- **Errors:** `401`, `422`.

### `POST /api/v1/conversations`

- **Purpose:** Create an empty conversation owned by the authenticated user.
- **Auth / Role:** Authenticated (any active role).
- **CSRF:** Required.
- **Request Body (`extra="forbid"`):**
  ```json
  { "title": "New Conversation" }
  ```
  (`title` optional, default `"New Conversation"`, `1..255` chars).
- **Response (`201 Created`):** `ConversationRead`.
- **Errors:** `401`, `403`, `422`.

### `POST /api/v1/conversations/start`

- **Purpose:** Run role-filtered RAG and atomically create a new conversation plus persisted user and assistant messages. If RAG/LLM generation fails, nothing is committed to SQLite.
- **Auth / Role:** Authenticated (any active role).
- **CSRF:** Required.
- **Request Body (`extra="forbid"`):**
  ```json
  { "content": "How many casual leave days are employees entitled to?" }
  ```
  (`content`: `1..2000` chars).
- **Response (`201 Created`):**
  ```json
  {
    "conversation": {
      "id": "uuid",
      "title": "How many casual leave days are employees entitled to?",
      "created_at": "2026-12-15T19:25:39Z",
      "updated_at": "2026-12-15T19:25:39.001000Z"
    },
    "user_message": {
      "id": "uuid",
      "role": "user",
      "content": "How many casual leave days are employees entitled to?",
      "citations_json": null,
      "abstained": false,
      "created_at": "2026-12-15T19:25:39Z"
    },
    "assistant_message": {
      "id": "uuid",
      "role": "assistant",
      "content": "Employees receive 8 paid casual leave days per calendar year [1].",
      "citations_json": [
        {
          "index": 1,
          "document_id": "uuid",
          "document_title": "Annual & Casual Leave Policy (Synthetic Demo)",
          "page_or_section": "Page 2",
          "snippet": "2. Casual Leave and Sick Leave..."
        }
      ],
      "abstained": false,
      "created_at": "2026-12-15T19:25:39.001000Z"
    },
    "retrieved_count": 3,
    "model_used": "gemini-3.5-flash-lite"
  }
  ```
- **Errors:** `400` (blank content), `401`, `403`, `422`, `502` (LLM unavailable/timeout/rate-limit).

### `GET /api/v1/conversations/{conversation_id}`

- **Purpose:** Retrieve an owned conversation and its ordered `messages` array. Messages
  whose evidence access cannot be verified are redacted with a placeholder and empty
  citation data. The response uses `Cache-Control: private, no-store`.
- **Auth / Role:** Authenticated owner only.
- **CSRF:** Not required.
- **Response (`200 OK`):** `ConversationDetailRead` (`ConversationRead` + `messages: MessageRead[]`).
- **Errors:** `401`, `404` (not found or not owned by caller).

### `POST /api/v1/conversations/{conversation_id}/messages`

- **Purpose:** Submit a follow-up question in an owned conversation using up to six
  contiguous, currently authorized messages as context, run role-filtered RAG, and
  persist both messages atomically upon success.
- **Auth / Role:** Authenticated owner only.
- **CSRF:** Required.
- **Request Body (`extra="forbid"`):** `{ "content": "1..2000 chars" }`.
- **Response (`201 Created`):** `SendMessageResponse` (same schema as `/conversations/start`).
- **Errors:** `400`, `401`, `403`, `404`, `422`, `502`.

### `DELETE /api/v1/conversations/{conversation_id}`

- **Purpose:** Permanently delete an owned conversation and cascade-delete its messages.
- **Auth / Role:** Authenticated owner only.
- **CSRF:** Required.
- **Response (`204 No Content`):** Empty body.
- **Errors:** `401`, `403`, `404`.

---

## 3. Knowledge Base / Documents

All Knowledge Base management endpoints require the **Administrator** (`admin`) role.

### `GET /api/v1/documents`

- **Purpose:** List uploaded documents with optional search and filtering.
- **Auth / Role:** `admin`.
- **CSRF:** Not required.
- **Query Parameters:**
  - `q` (`max 200` chars): search title or original filename.
  - `file_type`: `pdf`, `docx`, or `txt`.
  - `status`: `pending`, `processing`, `indexed`, `failed`, `deleting`, `delete_failed`.
  - `limit` (`1..100`, default `50`), `offset` (`>=0`, default `0`).
- **Response (`200 OK`):**
  ```json
  {
    "items": [
      {
        "id": "uuid",
        "title": "Annual & Casual Leave Policy (Synthetic Demo)",
        "original_filename": "02_leave_policy.pdf",
        "file_type": "pdf",
        "file_size_bytes": 1954,
        "allowed_roles": ["employee", "support_agent", "manager", "admin"],
        "status": "indexed",
        "chunk_count": 2,
        "error_message": null,
        "created_at": "2026-12-15T18:00:00Z",
        "updated_at": "2026-12-15T18:00:01Z"
      }
    ],
    "total": 6
  }
  ```
- **Errors:** `401`, `403`, `422`.

### `POST /api/v1/documents`

- **Purpose:** Upload (`multipart/form-data`), validate (streaming 10 MB cap, magic bytes, SHA-256 deduplication), chunk, embed, and index a `PDF`, `DOCX`, or `TXT` document into ChromaDB.
- **Auth / Role:** `admin`.
- **CSRF:** Required.
- **Form Fields:**
  - `file` (required): Uploaded file (`PDF`, `DOCX`, `TXT`, max 10 MB).
  - `title` (optional): Display title (defaults to sanitized filename stem).
  - `allowed_roles` (optional): JSON array or comma-separated list of valid roles (`admin` is always included).
- **Response (`201 Created`):** `DocumentRead` (status is `indexed` only after ChromaDB upsert succeeds; otherwise `failed` with `error_message`).
- **Errors:** `400` (unsupported type, empty/corrupted file, invalid roles), `401`, `403`, `409` (duplicate SHA-256 hash), `413` (exceeds 10 MB limit).

### `GET /api/v1/documents/{document_id}`

- **Purpose:** Inspect metadata and indexing status for a single document.
- **Auth / Role:** `admin`.
- **CSRF:** Not required.
- **Response (`200 OK`):** `DocumentRead`.
- **Errors:** `401`, `403`, `404`.

### `DELETE /api/v1/documents/{document_id}`

- **Purpose:** Safely delete associated ChromaDB vectors, stored file on disk, and SQLite metadata. If cleanup fails partway, marks status `delete_failed` so calling `DELETE` again retries cleanup safely.
- **Auth / Role:** `admin`.
- **CSRF:** Required.
- **Response (`204 No Content`):** Empty body.
- **Errors:** `401`, `403`, `404`, `500`/`502` (cleanup failure; record preserved as `delete_failed` for retry).

---

## 4. RAG (Direct Query)

### `POST /api/v1/rag/query`

- **Purpose:** Execute a stateless, role-filtered grounded RAG query without creating a conversation. Role is derived strictly from the authenticated session.
- **Auth / Role:** Authenticated (any active role).
- **CSRF:** Required.
- **Request Body (`extra="forbid"`):**
  ```json
  { "question": "What is the urgent ticket SLA response target?" }
  ```
  (`question`: `2..2000` chars).
- **Response (`200 OK`):**
  ```json
  {
    "answer": "Urgent tickets have a 30-minute initial response SLA [1].",
    "citations": [
      {
        "index": 1,
        "document_id": "uuid",
        "document_title": "Support Operations & SLA Playbook (Synthetic Demo)",
        "page_or_section": "Section 1",
        "snippet": "..."
      }
    ],
    "abstained": false,
    "retrieved_count": 2,
    "model_used": "gemini-3.5-flash-lite"
  }
  ```
- **Errors:** `401`, `403`, `422`, `502`.

---

## 5. Support Tickets

All Support Ticket endpoints require `support_agent`, `manager`, or `admin`. Regular `employee` users receive `403 Forbidden`.

### `GET /api/v1/tickets`

- **Purpose:** Search, filter, and paginate support tickets ordered by `updated_at DESC, created_at DESC`.
- **Auth / Role:** `support_agent`, `manager`, `admin`.
- **CSRF:** Not required.
- **Query Parameters:**
  - `q` (`max 200` chars): case-insensitive search across `ticket_key`, `title`, `description`, `requester_name`.
  - `status`: `open`, `in_progress`, `resolved`, `closed`.
  - `priority`: `low`, `medium`, `high`, `urgent`.
  - `category`: `it_access`, `hr_payroll`, `billing`, `bug`, `general`.
  - `assignee_id`: user UUID or literal `"unassigned"`.
  - `limit` (`1..100`, default `20`), `offset` (`>=0`, default `0`).
- **Response (`200 OK`):**
  ```json
  {
    "items": [
      {
        "id": "uuid",
        "ticket_key": "NX-101",
        "title": "VPN MFA token locked after device replacement [Synthetic Demo]",
        "description": "...",
        "status": "open",
        "priority": "urgent",
        "category": "it_access",
        "requester_name": "Tariq Mehmood (Demo)",
        "assignee_id": "uuid-or-null",
        "assignee_name": "Bilal Support",
        "assignee_email": "support@operiq.example.com",
        "ai_summary": null,
        "created_at": "2026-12-16T05:50:00Z",
        "updated_at": "2026-12-17T03:50:00Z"
      }
    ],
    "total": 10,
    "limit": 20,
    "offset": 0
  }
  ```
- **Errors:** `401`, `403`, `422`.

### `GET /api/v1/tickets/assignees`

- **Purpose:** List active staff members eligible for ticket assignment (`support_agent`, `manager`, `admin`; excludes `employee` accounts).
- **Auth / Role:** `support_agent`, `manager`, `admin`.
- **CSRF:** Not required.
- **Response (`200 OK`):** Array of `{ id, full_name, email, role }`.
- **Errors:** `401`, `403`.

### `POST /api/v1/tickets`

- **Purpose:** Create a new support ticket with collision-safe sequential `NX-1xx` key allocation and `open` initial status.
- **Auth / Role:** `support_agent`, `manager`, `admin`. (`support_agent` may only leave unassigned or self-assign.)
- **CSRF:** Required.
- **Request Body (`extra="forbid"`):**
  ```json
  {
    "title": "VPN access reset needed",
    "description": "Detailed description of the issue...",
    "priority": "high",
    "category": "it_access",
    "requester_name": "Sara Demo",
    "assignee_id": null
  }
  ```
- **Response (`201 Created`):** `TicketRead`.
- **Errors:** `400` (blank fields or invalid assignee/role), `401`, `403`, `409` (concurrent key retry exhausted), `422`.

### `GET /api/v1/tickets/{ticket_id}`

- **Purpose:** Fetch full details for a single ticket.
- **Auth / Role:** `support_agent`, `manager`, `admin`.
- **CSRF:** Not required.
- **Response (`200 OK`):** `TicketRead`.
- **Errors:** `401`, `403`, `404`.

### `PATCH /api/v1/tickets/{ticket_id}`

- **Purpose:** Partially update ticket `title`, `description`, `status`, `priority`, `category`, or `assignee_id` (pass `assignee_id: null` to unassign).
- **Auth / Role:** `support_agent`, `manager`, `admin`.
  - **Assignment rules:** `manager` and `admin` may assign/reassign any eligible staff member or unassign. `support_agent` may only self-assign an unassigned ticket or unassign their own ticket (attempting to assign/reassign others returns `403`).
  - **Status rules:** Closed tickets can only transition to `open` (reopen); direct `closed` → `resolved` or `closed` → `in_progress` returns `400 invalid_status_transition`.
- **CSRF:** Required.
- **Request Body (`extra="forbid"`):** Any non-empty subset of `TicketUpdate` fields.
- **Response (`200 OK`):** Updated `TicketRead`.
- **Errors:** `400`, `401`, `403`, `404`, `422`.

### `POST /api/v1/tickets/{ticket_id}/summarize`

- **Purpose:** Generate a grounded 2–4 sentence AI summary strictly from the selected ticket's `<ticket_record>`, persist it to `tickets.ai_summary`, and bump `updated_at`.
- **Auth / Role:** `support_agent`, `manager`, `admin`.
- **CSRF:** Required.
- **Response (`200 OK`):**
  ```json
  {
    "ticket": { "...TicketRead with updated ai_summary..." },
    "model_used": "gemini-3.5-flash-lite"
  }
  ```
- **Errors:** `401`, `403`, `404`, `502`.

### `POST /api/v1/tickets/{ticket_id}/ask`

- **Purpose:** Answer a targeted question strictly using facts in the selected ticket's `<ticket_record>`.
- **Auth / Role:** `support_agent`, `manager`, `admin`.
- **CSRF:** Required.
- **Request Body (`extra="forbid"`):** `{ "question": "2..1000 chars" }`.
- **Response (`200 OK`):**
  ```json
  {
    "ticket_id": "uuid",
    "ticket_key": "NX-101",
    "answer": "Based on the ticket record, the requester needs access before 2:00 PM.",
    "model_used": "gemini-3.5-flash-lite"
  }
  ```
- **Errors:** `400`, `401`, `403`, `404`, `422`, `502`.

---

## 6. Manager Overview

### `GET /api/v1/overview/metrics`

- **Purpose:** Compute live operational KPIs, status/priority distributions, team workload, active high/urgent attention queue, and recent ticket activity directly from SQLite.
- **Auth / Role:** `manager`, `admin`. (`employee` and `support_agent` receive `403 Forbidden`.)
- **CSRF:** Not required.
- **Query Parameters:**
  - `days` (optional, `1..365`): filters all ticket metrics, distributions, workload, and queues to tickets with `Ticket.created_at >= now - timedelta(days=days)`. Omit for all-time totals.
- **Response (`200 OK`):**
  ```json
  {
    "total_tickets": 10,
    "open_tickets": 3,
    "in_progress_tickets": 2,
    "resolved_tickets": 3,
    "closed_tickets": 2,
    "high_priority_tickets": 5,
    "urgent_tickets": 2,
    "unassigned_tickets": 2,
    "indexed_documents": 6,
    "range_days": null,
    "status_distribution": [
      { "key": "open", "label": "Open", "count": 3 },
      { "key": "in_progress", "label": "In Progress", "count": 2 },
      { "key": "resolved", "label": "Resolved", "count": 3 },
      { "key": "closed", "label": "Closed", "count": 2 }
    ],
    "priority_distribution": [
      { "key": "urgent", "label": "Urgent", "count": 2 },
      { "key": "high", "label": "High", "count": 3 },
      { "key": "medium", "label": "Medium", "count": 3 },
      { "key": "low", "label": "Low", "count": 2 }
    ],
    "agent_workload": [
      {
        "assignee_id": "uuid",
        "assignee_name": "Bilal Support",
        "assignee_role": "support_agent",
        "open_count": 1,
        "in_progress_count": 1,
        "resolved_count": 2,
        "closed_count": 0,
        "total_count": 4
      }
    ],
    "attention_tickets": [],
    "recent_tickets": []
  }
  ```
- **Errors:** `401`, `403`, `422`.

---

## 7. System & Health

### `GET /health/live`

- **Purpose:** Liveness probe confirming the FastAPI process is running.
- **Auth / Role:** Public.
- **Response (`200 OK`):** `{ "status": "ok", "service": "Operiq AI", "version": "0.1.0" }`.

### `GET /health/ready`

- **Purpose:** Readiness probe verifying the SQLite application tables and columns and the ChromaDB heartbeat. A missing application table or column returns `503` with `status: degraded` and `checks.sqlite: error`.
- **Auth / Role:** Public.
- **Response (`200 OK` or `503 Service Unavailable`):**
  ```json
  {
    "status": "ok",
    "checks": { "sqlite": "ok", "chroma": "ok" }
  }
  ```

### `GET /api/v1/system/status`

- **Purpose:** Non-sensitive runtime metadata for the frontend Settings view. Never exposes API keys or secrets.
- **Auth / Role:** Public.
- **Response (`200 OK`):**
  ```json
  {
    "app_name": "Operiq AI",
    "version": "0.1.0",
    "environment": "development",
    "llm_configured": true,
    "llm_model": "gemini-3.5-flash-lite",
    "embedding_model": "BAAI/bge-small-en-v1.5"
  }
  ```
