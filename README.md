# Operiq AI

Operiq AI is a portfolio project for finding company policy answers and handling internal
support tickets. Ask a question in plain language, inspect the cited policy, then use the
same workspace to triage or summarize a ticket. The sample company, policies, and tickets are fictional.

![Operiq AI Knowledge chat showing a cited answer about casual leave](docs/screenshots/knowledge-desktop.png)

## What you can try

- **Knowledge** answers questions from indexed PDF, DOCX, and TXT files. It supports saved follow-ups,
  source previews, and an explicit insufficient-evidence response.
- **Access controls** limit which documents and tools each role can use. Saved Knowledge replies
  lose visibility when the user loses access to a source they relied on.
- **Support tickets** supports search, assignment, status changes, and summaries of selected tickets.
  A manager view shows operational metrics from the local ticket database.
- **Agent** is a read-only local pilot for the fictional policy corpus and support tickets. It can
  choose search, lookup, and summary tools where the active role permits them. Each query stands
  alone. Agent is disabled by default and unavailable in production.

## How it works

| Layer | Stack |
| --- | --- |
| Frontend | Next.js, React, TypeScript, Tailwind CSS |
| API and storage | FastAPI, SQLAlchemy, Alembic, SQLite |
| Knowledge retrieval | FastEmbed with BGE Small, embedded ChromaDB |
| Generation | Google Gemini `gemini-3.5-flash-lite` via the OpenAI-compatible API |
| Agent pilot | LangChain with bounded tool and provider calls |

The backend applies access checks before sending retrieved evidence to the model.
References link to validated source passages. Answer quality still depends on retrieval
and model output. The [answer-quality report](docs/phase-5-answer-quality.md) includes
before-and-after examples, measured failures, and the provider comparison.

## Run locally

Use Python 3.12 and Node.js 22 or newer. Clone the repository, copy `.env.example` to
`.env` at the root, and set `LLM_API_KEY` to your Gemini key. Keep the Gemini endpoint and
model from the template. Choose a new local-only `DEMO_SEED_PASSWORD` (12–128 characters)
for the fictional workspace. Keep `.env` out of Git.

From `backend/`, create and activate a Python 3.12 virtual environment, then run:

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

In a second terminal:

```sh
cd frontend
npm ci
npm run dev
```

Open [localhost:3000](http://localhost:3000). The local test accounts use the password
you set in `.env`.

| Role | Local account |
| --- | --- |
| Employee | `employee@operiq.example.com` |
| Support | `support@operiq.example.com` |
| Manager | `manager@operiq.example.com` |
| Administrator | `admin@operiq.example.com` |

Try **“How many paid casual leave days do employees get each year?”** followed by
**“Can I carry them over?”** To try Agent, follow the [local pilot setup](docs/agent.md).

For an existing database, use the [sample account upgrade](docs/development.md#upgrade-existing-sample-accounts)
before reseeding. For the revised policy fixture in a separate workspace, use the
[isolated reseed](docs/evaluation.md#safe-reseed-and-reindex).

## Mobile Agent preview

<img src="docs/screenshots/agent-mobile.png" alt="Operiq AI on mobile showing a fictional policy answer and its source citation" width="390">

## Project notes

- [Development and checks](docs/development.md)
- [Architecture and permissions](docs/architecture.md)
- [API reference](docs/api.md)
- [Evaluation and sample workspace](docs/evaluation.md)
- [Revocation and reliability](docs/phase-4-security.md)
- [Branding, compatibility, and final verification](docs/phase-6-readiness.md)
