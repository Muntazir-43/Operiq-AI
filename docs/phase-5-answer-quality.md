# Phase 5 answer quality

## Findings and changes

- The earlier scripted browser model emitted generic source-list replies by design. Live
  Gemini answered direct questions in the baseline. It abstained on both short follow-ups
  because retrieval embedded only the current wording, leaving out the topic that was
  available to generation. Knowledge now uses the last independently phrased user
  question as retrieval context for short references. It checks access before using the
  context and again before generation.
- Knowledge previously sent the vector metadata preview to the model. Agent capped that
  preview again. Both now use up to 1,600 characters of the original indexed passage when
  available. Existing embeddings, source identifiers, SQLite authorization, Agent
  allowlists, and execution limits are preserved. The browser revealed that a source
  preview could start with an unrelated paragraph and clip the relevant passage.
  Previews now pick the closest matching paragraph within the cited passage and retain
  the existing display budget.
- Prompts ask for the requested fact first, precise source references, and an explicit
  gap when only some parts can be answered. Reference-only output abstains. Internal
  abstention labels are removed from partial responses. Agent keeps its independent,
  read-only request model and now gets clearer directions for exact-ticket summaries.
  Summary generation distinguishes the recorded assignee, requested action, and deadline.
- Local test accounts, fictional sample tickets, and the limited Agent pilot have
  clearer labels. Fixture titles and hashes, the underlying dataset, and technical
  identifiers were preserved.

## Live comparison

The [runner](../backend/eval/answer_quality.py) creates a fresh migrated SQLite, upload,
and Chroma workspace, then uses the app's authenticated HTTP endpoints via ASGI with
cached `BAAI/bge-small-en-v1.5` embeddings. The same 13 synthetic requests were run
before and after changes for both providers. There were seven Knowledge requests
(including two dependent follow-ups and three multi-part cases), five Agent requests
(including an unsupported question and a role-denied question), and one saved ticket
summary. Agent tool execution and HTTP statuses were recorded by the existing safe logger.

For each case, review required a direct response to the request, material claims supported
by the fictional source, and an appropriate limit or abstention for missing evidence.
References were checked against their cited section or ticket. These scores come from
inspection of actual text and source records, with no independent human reviewer or
held-out set. Each column is a single run. An error is counted as an unsuccessful case.

| Outcome | Gemini before | Gemini after | Groq before | Groq after |
|---|---:|---:|---:|---:|
| Knowledge cases meeting the rubric | 4/7 | 7/7 | 3/7 | 5/7 |
| Agent cases meeting the rubric | 4/5 | 5/5 | 1/5 | 1/5 |
| Agent request errors | 0/5 | 0/5 | 4/5 | 4/5 |
| Knowledge median latency, including first request | 1.12 s | 2.66 s | 0.99 s | 0.85 s |
| Agent median latency on completed requests | 4.52 s | 4.91 s | 1.32 s (n=1) | 1.85 s (n=1) |

Live Gemini examples from the comparison:

| Request | Before | After |
|---|---|---|
| “Can I carry them over to next year?” | “I could not find sufficient evidence…” | “Casual leave does not carry over [1].” |
| “And how many can I take in a row?” | “I could not find sufficient evidence…” | “Casual leave may be taken for up to 2 consecutive working days [1].” |
| Annual leave and volunteer days | Abstained on the whole question. | “Full-time employees receive 20 paid annual leave days per calendar year [1]. I couldn't verify the number of paid volunteer days.” |
| Agent summary of `NX-101` | Chose ticket details, then abstained. | Chose the summary tool and reported the VPN MFA issue, urgent priority, and requested helpdesk-verified reset with `[T1]`. |
| Saved summary of `NX-101` | “unassigned or assigned to Bilal Support” | “The ticket status is open, priority is urgent, and the assignee is Bilal Support.” It also correctly states the requested reset and that access was needed by 2:00 PM. |

The short leave replies also added unnecessary caveats about other leave types. The Agent
summary contained the redundant phrase “The urgency is urgent.” Groq's final device-loss
answer says to report when the device was found, and its leave answer omits the full-time
qualifier. The final Groq ticket summary attached the 2:00 PM deadline to the reset.
The source states that deadline for access to release documentation.

## Providers

Gemini used `gemini-3.5-flash-lite`. Groq used `openai/gpt-oss-20b` through the existing
OpenAI-compatible Knowledge adapter and an explicitly selected comparison-only Agent
model. Groq made valid local tool calls and completed the single-source leave answer.
In the final matched batch, it returned upstream HTTP 429 four times, including on
the nested summary call after correctly selecting the summary tool. Gemini completed
all matched requests in both runs. Gemini remains the configured provider. No
runtime provider selection or fallback was added.

With the Groq summary case run in isolation, all three provider calls returned HTTP 200,
and the response correctly described the ticket with `[T1]`. This confirms that the
model can complete this tool path within quota.

Published standard text rates per million input/output tokens were $0.30/$2.50 for
Gemini and $0.17/$0.36 for Groq. Groq lists free-tier limits of 10 requests/minute and
8,000 tokens/minute for this model. Account tier, billing, and the particular limit
behind each 429 were unverified. Agent can use several calls per user request.
[Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.5-flash-lite) ·
[Groq models and pricing](https://console.groq.com/docs/models) ·
[Groq limits](https://console.groq.com/docs/rate-limits) ·
[Groq local tool use](https://console.groq.com/docs/tool-use/overview)

To reproduce the current runs, use an unused workspace for each command from `backend/`.

```powershell
python -m eval.answer_quality --provider gemini --workspace ../scratch/phase5-gemini
python -m eval.answer_quality --provider groq --workspace ../scratch/phase5-groq
python -m eval.answer_quality --provider groq --case A3 --workspace ../scratch/phase5-groq-summary
```

## Browser verification and remaining limits

All 95 backend tests passed after the final preview change. Ruff, mypy, pip dependency
checks, frontend ESLint, and the Next.js production build with TypeScript also passed.

The local frontend used real Gemini behind the application API and an isolated
fictional workspace. Knowledge answered the casual-leave question and its carryover
follow-up, with the page 2 citation preview. At a 390 px viewport, Agent answered the
device-loss question and its citation opened directly on the paragraph covering the
reporting window and required details. The page width matched the viewport. That
browser Agent request took 25.1 s end to end, including retrieval and both provider calls.
Ticket summaries were examined through the authenticated API during the live comparison.

The follow-up heuristic handles short references to a recent topic. Abrupt topic
changes or longer conversations can still require a more explicit question. Agent
requests are independent. The live sample is small and both providers can vary between
runs. Citation previews show one bounded paragraph, so a single preview may omit
support elsewhere in the cited section.

## Implementation files

- Knowledge and evidence: `backend/app/rag/{citation_builder,pipeline,prompt_templates,vector_store}.py`.
- Agent and ticket summaries: `backend/app/agent/{evidence,runner,tools}.py` and
  `backend/app/services/ticket_service.py`.
- Evaluation and regressions: `backend/eval/answer_quality.py` and
  `backend/tests/test_rag_retrieval_and_security.py`.
- Wording: `frontend/src/app/(auth)/login/page.tsx`,
  `frontend/src/app/(dashboard)/page.tsx`, `frontend/src/app/(dashboard)/tickets/page.tsx`,
  `README.md`, and `docs/{agent,architecture,development,evaluation}.md`.
