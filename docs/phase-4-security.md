# Phase 4 security and reliability

## Upgrade and saved Knowledge access

Back up SQLite and use the intended environment configuration. From `backend/`, run
`python -m alembic upgrade head` before starting the updated backend. Revision
`8cf3a2d21f4b` adds a nullable `messages.source_document_ids` column. It preserves existing
rows and leaves their provenance unknown. It requires no document reseed or reindex.
Downgrading this revision drops the provenance recorded after the upgrade.

Knowledge checks indexed state and ACLs in SQLite before model generation and checks again
before exposing the answer. Each saved answer depends on all documents that entered the
prompt, including sources inherited from reused history. User follow-ups are also associated
with the authorized history they followed. One unavailable dependency hides the whole
affected message and its citations. Follow-up prompts reuse only a contiguous suffix with
verifiable provenance. An empty source list describes a known source-free message.

Legacy assistant messages display a placeholder, including replies that already have
citations. Their citations could establish only a subset of the sources used to generate
the reply. Legacy follow-up prompts are also hidden because they may quote a prior reply.
The first user-authored question and title remain visible to the owner, with legacy
questions excluded from subsequent model history. Saved text remains in SQLite, and web
clients refresh it when the thread is reopened, the tab becomes visible, or a follow-up
is saved. Previously delivered content and text users independently paste into a new
prompt remain outside this revocation policy.

Grouped numeric citations resolve against the current authorized prompt and display as
individual references. Invalid indices are stripped, and an answer with no verified
reference becomes an abstention. Reference validity establishes source identity. The
evidence still needs to support the claim.

## Document lifecycle and tickets

- SQLite claims the upload hash before a file or vectors are written. Duplicate uploads
  return HTTP 409. Deletion claims the row before clearing vectors and files, and returns
  HTTP 409 during indexing or another deletion. Failed cleanup can be retried through the
  usual deletion endpoint.
- After a hard process stop, a row may still show `processing` or `deleting`. Stop all
  application workers and back up SQLite, uploads, and Chroma together before recovering.
  Verify the exact document ID and status in SQLite. If the operation was interrupted and
  the owner has approved cleanup, change only that row from the verified in-progress state
  to `delete_failed` and use the normal delete action to reconcile all three stores. Keep
  an original copy if the document needs to be uploaded again. Do not change in-progress
  states while any workers may still own them.
- Ticket edits compare the version that was actually validated. One competing claim
  succeeds, and stale writes receive HTTP 409. A summary generated from an outdated
  snapshot is discarded. A substantive edit clears a previously saved summary.

## Chroma advisory review

PyPI lists `chromadb==1.5.9` as the latest release at review time. The four advisories
still list affected ranges covering that pin and no patched version. Operiq uses
`PersistentClient` in the application process with local embeddings. The app does not
expose Chroma's server routes, accept collection/model configuration from requests, or
rely on Chroma tenant authorization. Preserve that deployment boundary. Review upstream
releases and test persistence compatibility against a copy of the store before upgrading.
[PyPI](https://pypi.org/project/chromadb/#history) ·
[CVE-2026-45829](https://github.com/advisories/GHSA-f4j7-r4q5-qw2c) ·
[CVE-2026-45833](https://github.com/advisories/GHSA-36p7-vc44-83pf) ·
[CVE-2026-45830](https://github.com/advisories/GHSA-2wm9-hf6c-p5cr) ·
[CVE-2026-45831](https://github.com/advisories/GHSA-xph7-9rjv-w5fr)

## Evaluation

From `backend/`, use a fresh directory for each run. The live command uses only
the labeled synthetic subset and requires the configured Gemini provider.

```powershell
python -m eval.run --workspace ../scratch/phase4-retrieval
python -m eval.run --live --workspace ../scratch/phase4-gemini
python -m eval.run --live --case a07 --case a10 --workspace ../scratch/phase4-429-followup
```

The 32-case BGE run with scripted generation matched Phase 3's section-level
precision and recall at k=1, 3 and 5. Isolation passed 32/32. Abstention matched
16/20 Knowledge and 10/12 Agent labels, the same as Phase 3.

| Synthetic live metric | Phase 3 | Phase 4 |
|---|---:|---:|
| Knowledge outcomes | 5 answers, 2 abstentions | 5 answers, 2 abstentions |
| Knowledge answers with valid citations | 4/5 | 5/5 |
| Knowledge abstention / isolation | 7/7 · 7/7 | 7/7 · 7/7 |
| Agent outcomes | 3 answers, 1 abstention, 2 errors | 2 answers, 2 abstentions, 2 errors |
| Agent abstention / isolation on completed requests | 3/4 · 4/4 | 2/4 · 4/4 |
| Agent tool sets matching labels on completed requests | 4/4 | 4/4 |
| Knowledge p50 / p95 latency | 1.28 / 5.54 s | 0.85 / 5.14 s |
| Agent p50 / p95 latency, including errors | 3.28 / 8.50 s | 3.83 / 8.22 s |

Case `k06` returned validated citations on the live rerun. The mixed grouped-marker
regression is independently covered by a deterministic test. Agent case `a05` completed
the summary tool and returned a valid ticket reference. Its earlier abstention did not
reproduce. Cases `a03` and `a04` chose the expected tool and the model explicitly
abstained after successful HTTP calls. Cases `a07` and `a10` reproduced the earlier
failures, with Gemini HTTP 429 before any tool executed. The provider's exact quota cause
and the causes of the previous run's abstentions remain unverified. Agent now maps upstream
429 to HTTP 503 and keeps the `agent_failure` code. It records bounded diagnostics with
tool counts, HTTP statuses and fixed outcome categories. It performs no automatic retry.
The isolated `a07` and `a10` retry received only HTTP 200 responses and correctly
abstained on both requests. One of the two matched the expected tool set. These calls
are separate from the 13-case comparison.

These are descriptive results from a small, author-labeled dataset. The scripted
generator does not measure live answer quality, and the live run used automated
reference and answer-key checks without an independent human review. Agent stays
disabled by default and remains a synthetic, non-production pilot.

## Implementation files

- Migration and transcript access: `backend/alembic/versions/8cf3a2d21f4b_message_provenance.py`,
  `backend/app/models/conversation.py`, `backend/app/services/conversation_service.py`,
  `backend/app/services/document_access.py`, and `backend/app/api/v1/{conversations,rag}.py`.
- Grounding, lifecycle, and diagnostics: `backend/app/rag/{pipeline,citation_builder}.py`,
  `backend/app/services/{document_service,ticket_service}.py`, and
  `backend/app/agent/{runner,evidence}.py`.
- Browser behavior: `frontend/src/app/(dashboard)/page.tsx` and `frontend/src/lib/api.ts`.
- Evaluation and tests: `backend/eval/run.py` and
  `backend/tests/{test_phase4_security_and_concurrency,test_database_models,test_rag_retrieval_and_security,test_agent}.py`.
- Documentation: this report and `docs/{agent,api,architecture,evaluation}.md`.
