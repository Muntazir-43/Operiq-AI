# Operiq AI fictional corpus and evaluation

For the live answer review and Gemini/Groq comparison, see the
[Phase 5 answer-quality report](phase-5-answer-quality.md).

Revision 3.0 contains seven fictional policies in PDF, DOCX, and TXT. The topics are working practices, leave, expenses, onboarding, management, support operations, and security. The original synthetic bridge code and ticket identifiers remain stable for compatibility.

<a id="safe-demo-reseed-and-reindex"></a>

## Safe reseed and reindex

Use a **new directory** for each sample workspace. The command refuses an existing target and creates a separate migrated SQLite database, upload directory, and Chroma index. It seeds local test accounts, fictional tickets, and fictional policy documents. The existing stores and saved conversations stay where they are.

From `backend/` with the project's Python environment active:

```powershell
$demo = Join-Path $env:TEMP 'operiq-demo-v3'
python -m app.db.seed_sample_docs --fresh-workspace $demo
```

When the command reports seven indexed documents, point a **separate local backend process** to the new paths:

```powershell
$env:DATABASE_URL = "sqlite+aiosqlite:///$((Join-Path $demo 'demo.db').Replace('\', '/'))"
$env:UPLOAD_DIR = Join-Path $demo 'documents'
$env:CHROMA_PERSIST_DIR = Join-Path $demo 'chroma'
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Sign in with a local test account and ask Knowledge mode about the fictional policies. To try Agent mode, follow [the Gemini smoke and opt-in instructions](agent.md#setup-and-gemini-verification) and restart the local backend. Keep the current corpus files together with the index. A changed document hash requires a new index, and the Agent allowlist is loaded at startup.

On a workspace that already contains these exact files, rerunning the ordinary seeder is idempotent and verifies the vector counts. It refuses a mixed corpus with a matching filename and different bytes. If initialization fails, preserve both the original and partial directories and retry into another unused directory. Any destructive reset of an existing workspace is a separate action that requires explicit confirmation.

## Reproduce the evaluation

The [JSONL cases](../backend/eval/cases.jsonl) contain 20 Knowledge and 12 Agent questions with role, intent, target document sections or ticket keys, and answer-key cues. Start from `backend/` with the dev requirements installed. Each run requires an unused directory and writes its results there.

```powershell
# Cached real embeddings, deterministic model fixtures, complete dataset
python -m eval.run --workspace (Join-Path $env:TEMP 'operiq-eval-retrieval-v3')

# Optional deterministic embedding substitute for offline harness checks
python -m eval.run --lexical --workspace (Join-Path $env:TEMP 'operiq-eval-lexical-v3')

# Optional live Gemini subset. Only approved synthetic questions and evidence leave the process.
python -m eval.run --live --workspace (Join-Path $env:TEMP 'operiq-eval-gemini-v3')
```

The default model consumes the existing FastEmbed cache. Set `HF_HUB_OFFLINE=1` to require cached weights. The live run uses the configured Gemini endpoint and model, selecting the 13 rows labeled `live`. Provider errors are tracked separately. No real database, documents, or ticket history are used.

### Reading the scores

- **Retrieval:** report macro Precision@1/3/5 and Recall@1/3/5 over cases with authorized section labels. Duplicate chunks within the first k count once toward relevant hits, and missing ranks are misses. Raw ranking uses the role filter and zero score floor; served ranking uses the application's configured floor. Agent rankings reflect its executed retrieval tools, and ticket-only cases are excluded.
- **Citation validity:** check document identity/location against request retrieval and ticket identities against the synthetic registry. Count only responses with references in each validity denominator. Support for a factual claim requires separately inspecting the cited material.
- **Quality and abstention:** answer-key matches are narrow string cues for the live run. Review answer relevance and claim support against the case and cited source separately. Abstention and isolation have their own counters. Report provider failures independently.
- **Agent and latency:** live tool selection compares the observed tool set with the case label, allowing no tool for unsupported requests. Scripted tool calls verify orchestration and are excluded from live tool-choice scores. The JSON includes operation outcomes, provider and tool call counts for Agent mode, and end-to-end path latency. Small samples and warm caches make timing descriptive.

Saved Knowledge replies now require complete provenance and current access. See the
[Phase 4 migration and reliability notes](phase-4-security.md) for the legacy behavior,
reproduction commands, and the comparison with the Phase 3 baseline.
