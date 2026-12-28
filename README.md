# Operiq AI

Operiq AI is a personal portfolio project for finding company policies and working through
internal support tickets. Employees can ask a question without reading several documents.
Support staff can find the right ticket, update it, and generate a summary. Managers can see
how ticket work is distributed. Administrators manage which roles can search uploaded documents.

The company, policies, accounts, and tickets shown here are fictional.

![Knowledge chat with a cited casual-leave answer and a carryover follow-up](docs/screenshots/knowledge-desktop.png)

*Knowledge keeps the topic of a saved conversation, so a follow-up can refer to the previous question.*

## A practical walkthrough

1. **Ask a policy question.** In **AI Assistant → Knowledge**, ask “How many paid casual leave days do employees get each year?” Open the citation to read the policy passage, then ask “Can I carry them over?”
2. **Work on a ticket.** As Support, open **Support Tickets** and filter by status or priority. Select a ticket to review its details, update it, generate a saved summary, or ask AI a question about that ticket.
3. **Try Agent on a sample ticket.** With the local pilot enabled, switch to **Agent** and ask “Summarize ticket NX-101.” The reply may include a ticket reference. Use **Support Tickets** for a complete list of tickets or to summarize a ticket you created.
4. **Review the workspace.** Managers can see ticket counts, priorities, and workload in **Manager Overview**. Administrators can upload PDF, DOCX, or TXT documents, set allowed roles at upload, monitor indexing, and remove documents in **Knowledge Base**.

## Roles and permissions

| Role | Knowledge and own chats | Support Tickets | Ticket assignment | Manager Overview | Document management | Agent tools when enabled |
| --- | --- | --- | --- | --- | --- | --- |
| Employee | Role-allowed documents | — | — | — | — | Approved policy search |
| Support Agent | Role-allowed documents | View, create, update, summarize, and ask about tickets | Claim unassigned tickets for yourself or release your own | — | — | Approved policy and sample ticket tools |
| Manager | Role-allowed documents | View, create, update, summarize, and ask about tickets | Assign or reassign to eligible staff, or unassign | Yes | — | Approved policy and sample ticket tools |
| Administrator | All indexed documents | View, create, update, summarize, and ask about tickets | Assign or reassign to eligible staff, or unassign | Yes | Upload, set role visibility on upload, list, and delete | Approved policy and sample ticket tools |

All four roles can open Settings. Ticket assignees must be active Support Agents, Managers,
or Administrators. The API enforces permissions even when a request bypasses the frontend.
[Permissions and architecture](docs/architecture.md) · [API reference](docs/api.md)

## Knowledge and Agent

**Knowledge** uses retrieval-augmented generation (RAG). RAG means the app finds relevant
passages before asking the AI to answer. On upload, FastEmbed turns passages into numerical
representations of meaning, called embeddings. ChromaDB uses those embeddings to find
similar text. FastAPI verifies document access before giving Gemini the relevant passages.

Citations show where an answer came from. They give you evidence to inspect, but do not
guarantee every claim is correct. When the evidence is insufficient, the app can abstain.
Saved conversations are scoped to their owners. The backend rechecks source access before
showing affected replies or reusing them as context. Older replies without enough source
information are handled conservatively. [Saved conversation safeguards](docs/phase-4-security.md)

**Agent** can choose a read-only tool, such as searching approved policies, finding a sample
ticket, or generating a temporary ticket summary. The backend checks the caller’s role and
whether the data is in the approved fictional set. Each query stands alone and is not saved.
The pilot is off by default, is unavailable in production, and does not cover new tickets or
general user uploads. Tool calls and execution time are bounded, and provider or citation
failures can still produce an error or an abstention. [Agent setup and limits](docs/agent.md)

## Architecture and stack

```mermaid
flowchart LR
    Browser["Browser / Next.js"] --> API["FastAPI"]
    API --> DB["SQLite: users, chats, documents, tickets"]
    API --> Index["FastEmbed + ChromaDB: policy search"]
    API --> Agent["LangChain: optional read-only tools"]
    Agent --> DB
    Agent --> Index
    API --> Gemini["Gemini: answer generation"]
    Agent --> Gemini
```

| Layer | Technology |
| --- | --- |
| Interface | Next.js, React, TypeScript, Tailwind CSS |
| API and database | FastAPI, SQLAlchemy, Alembic, SQLite |
| Local policy search | FastEmbed with BGE Small and embedded ChromaDB |
| Model | Google Gemini `gemini-3.5-flash-lite` via its OpenAI-compatible endpoint |
| Agent pilot | LangChain |

## Run locally

Use Python 3.12 and Node.js 22 or newer. Clone the repository and copy `.env.example` to
`.env` at the project root. Set `LLM_API_KEY` to a Gemini key and keep the endpoint and model
from the template. Choose a new local-only `DEMO_SEED_PASSWORD` (12–128 characters).
Keep `.env` out of Git.

From `backend/`, create and activate a Python 3.12 virtual environment:

```sh
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m app.rag.warmup
python -m app.db.seed
python -m app.db.seed_sample_docs
python -m app.db.seed_sample_tickets
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, from the repository root:

```sh
cd frontend
npm ci
npm run dev
```

Open [localhost:3000](http://localhost:3000). The backend readiness check is at
[localhost:8000/health/ready](http://localhost:8000/health/ready). Use the password you
configured for the local sample accounts.

| Role | Local account |
| --- | --- |
| Employee | `employee@operiq.example.com` |
| Support Agent | `support@operiq.example.com` |
| Manager | `manager@operiq.example.com` |
| Administrator | `admin@operiq.example.com` |

For an existing database, follow the [sample account upgrade](docs/development.md#upgrade-existing-sample-accounts)
before reseeding. Use an [isolated sample workspace](docs/evaluation.md#safe-reseed-and-reindex)
to try the revised fictional corpus without disturbing existing data. For the optional pilot,
follow the [Gemini smoke test and enablement steps](docs/agent.md#setup-and-gemini-verification).

## Tests and evaluation

From `backend/` with the virtual environment active:

```sh
python -m pytest -q
python -m ruff check app tests eval
python -m mypy app
```

From `frontend/`:

```sh
npm run typecheck
npm run lint
npm run build
```

Automated tests cover roles, saved chat access, document indexing and deletion, ticket
assignment, and citation handling. The evaluation guide also shows how to check retrieval
with cached embeddings and opt in to live Gemini tests using a fresh fictional workspace.
[Development and checks](docs/development.md) · [Evaluation guide](docs/evaluation.md) ·
[Answer-quality review](docs/phase-5-answer-quality.md)

## Screenshots

These captures use the running application with fictional accounts and records.

![Operiq sign-in screen with blank credential fields and fictional account shortcuts](docs/screenshots/login.png)

*The sign-in screen offers local sample-account shortcuts.*

![Source panel showing the cited casual-leave passage and page number](docs/screenshots/knowledge-citation.png)

*Source preview showing the excerpt behind a Knowledge answer.*

<img src="docs/screenshots/agent-mobile.png" alt="Mobile Agent response with a citation for the device-loss policy" width="390">

*The optional Agent pilot answering a fictional policy question on mobile.*

![Agent summary of sample ticket NX-101 with a ticket reference](docs/screenshots/agent-ticket.png)

*Agent summarizes a seeded ticket and links back to its record.*

![Administrator Knowledge Base with indexed files, roles, and status](docs/screenshots/document-management.png)

*Administrators can inspect document access roles and indexing status.*

![Support Tickets list, search filters, and detail panel for sample ticket NX-101](docs/screenshots/support-tickets.png)

*The ticket workspace provides search, status and priority filters, and access to ticket details.*

![Manager Overview dashboard with fictional ticket totals, status, and priority breakdowns](docs/screenshots/manager-overview.png)

*Manager Overview reports metrics from the local ticket database.*

![Settings page showing the fictional administrator account and system status](docs/screenshots/settings.png)

*Settings shows the signed-in account, role, and connectivity checks.*

## Current limitations and next steps

This is a local portfolio project. Answers depend on the quality and relevance of indexed
text and on the model’s response. Follow-up matching is heuristic, and scanned uploads may
need an OCR step before indexing. SQLite and ChromaDB are local, and the Agent pilot is
restricted to approved fictional data. Provider outages and rate limits can affect AI requests.

Useful next steps would be to broaden the reviewed evaluation set, improve scanning and
document extraction for more file types, and give clearer feedback when no matching policy
or ticket is found. [Known issues and final verification](docs/phase-6-readiness.md)

## Author

Built by [Muntazir Mehdi](https://github.com/Muntazir-43).
