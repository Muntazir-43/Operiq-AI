# Operiq AI Agent pilot

Knowledge is the default. Agent is an optional, read-only local pilot for fictional policies and support tickets. Use only fictional questions and records. Keep real company documents, ticket information, and credentials out of prompts.

## Setup and Gemini verification

Install the pinned backend requirements with `python -m pip install -r requirements.txt` in the backend Python 3.12 environment. The direct additions are `langchain==1.7.1` and `langchain-openai==1.8.11`. LangGraph and LangSmith are transitive framework dependencies; the app does not run a separate graph service, configure a checkpointer, or enable external tracing. The existing OpenAI SDK adapter still handles Knowledge mode and the established ticket endpoints.

Use the existing `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_TIMEOUT_SECONDS` and `LLM_TEMPERATURE` settings. The pilot accepts the Gemini Chat Completions compatibility endpoint at `https://generativelanguage.googleapis.com/v1beta/openai/` and a configured Gemini model. The adapter preserves Google's opaque tool continuation metadata only within the current request. It neither displays nor logs the metadata.

From `backend/`, with the project's Python environment active, run `python -m app.agent.smoke`. This consumes up to two calls and uses only a fictional receipt lookup. Success requires a dynamically chosen typed tool, the expected order number, and the generated receipt returned by the model after tool execution. Keep `AGENT_ENABLED=false` if the smoke test fails. Once it passes, use `AGENT_ENABLED=true` with a local sample database, run the existing migration and seeding commands, and restart the backend. The pilot is unavailable in production.

## Tool access and evidence

After a corpus update, follow the [isolated reseed workflow](evaluation.md#safe-reseed-and-reindex). The agent reads the checked-in sample hashes at startup and compares them with SQLite and vector provenance, so old indexes need to be rebuilt in the new workspace.

| Tool | Input | Access and output |
|---|---|---|
| `search_knowledge_base` | Query up to 2,000 characters, optional top-k from 1 to 5 | All roles. Uses the current role prefilter and relevance threshold, checks SQLite status, role, and sample document hash, and returns bounded passages with source locations. |
| `search_support_tickets` | Query up to 200 characters, optional status, priority, category | Support agent, manager and admin. Searches the fictional tickets using the current ticket service, with up to five results. |
| `get_ticket_details` | Exact ticket key or UUID | Same staff roles. Returns the necessary fields and a bounded description, with no assignee or requester data. |
| `summarize_support_ticket` | Exact ticket key or UUID | Same staff roles. Generates against a single authorized snapshot and omits people fields. The result is ephemeral. The existing explicit summarize endpoint still persists its result. |

FastAPI authenticates the caller and checks CSRF before invoking an in-process LangChain `create_agent` graph. The model selects from the caller's eligible tools. The runtime receives identity and services separately from model arguments. Every tool independently checks current user status and role. The pilot recognizes sample documents by hash and matching vector provenance and fictional tickets by matching their seed content.

Evidence gets opaque, request-local reference tokens. The API converts accepted document references into the existing `[n]` citation format and returns ticket references separately as `[Tn]`. The agent checks evidence again before passing it to the model and before returning an answer. A document leaving scope or a ticket snapshot becoming stale discards the in-flight evidence. A role change ends the request. Answers without a valid reference abstain, and model/provider failures use the standard error envelope. The [Phase 5 report](phase-5-answer-quality.md) reviews factual support independently of reference validity.

## API contract

`POST /api/v1/agent/query` accepts `{ "question": "What does the synthetic leave policy say?" }` using the current session cookie and `X-CSRF-Token`. Questions are trimmed and limited to 2,000 characters. HTTP 200 returns `answer`, `citations` (the existing document citation objects), `ticket_references` (each with `index`, `ticket_id`, `ticket_key`, `title`) and `abstained`. Successful responses use `Cache-Control: no-store`. Disabled mode returns `404` with the standard error envelope. Authentication, CSRF and validation errors retain their usual handling. Operational failures use safe `502`, execution-limit `503`, or timeout `504` responses as applicable.

`GET /api/v1/system/status` reports `agent_enabled`. The assistant shows the compact mode selector only when that capability is available. Entering Agent mode does not submit saved history. Leaving it discards the temporary result. Document citations use the existing source preview and ticket links open the established ticket workspace for eligible roles.

## Limits and rollout boundary

The defaults are four tool calls, four provider attempts including nested summaries, one summary, five search results, 45 seconds total, two concurrent requests per process, and a fixed 12-step graph limit. The SDK is configured with zero retries. Model traffic is bounded by the request deadline and context/output limits. Tool calls use short-lived database sessions, and the agent serializes tool execution per request. Operational logs contain request correlation, timings, allow-listed tool names, counts and safe outcomes.

Agent requests write no tickets, conversations, or source records. Agent results remain
in page memory only. For saved Knowledge conversations, see the
[Phase 4 provenance and legacy-message policy](phase-4-security.md#upgrade-and-saved-knowledge-access).
Keep this pilot on synthetic data until broader security and provider data-handling
requirements have been addressed.
