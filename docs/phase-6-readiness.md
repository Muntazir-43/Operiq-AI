# Phase 6 branding and portfolio verification

The supplied Operiq logo is used in the shared brand component and the browser favicon.
The app image is a square, transparent derivative of the original artwork, with the
existing 28, 32, and 40 px display sizes. The favicon contains 16, 32, 48, and 64 px frames.
The [README](../README.md) shows real browser captures from the fictional workspace.

## Local accounts and compatibility

New samples use the four role addresses under `operiq.example.com` and a locally
configured `DEMO_SEED_PASSWORD`. The [preview and update procedure](development.md#upgrade-existing-sample-accounts)
requires the old sample password and explicit confirmation. The tests verify that it
retains user IDs, existing sessions, and record ownership, and that it rejects address
collisions. The existing local database and credentials were left in place.

SQLite filenames and record IDs, Chroma collection names, cookie names, JWT issuer
and audience, ticket keys, the browser chat event, the Python package name, and the
Git remote retain their existing identifiers. Legacy addresses are recognized only
by sample-account maintenance. Existing stored documents keep their original text,
and the exact earlier manager fixture remains within the original Agent role scope.
The new fictional manager fixture and evaluation use the Operiq-branded bridge code.

## Verification

97 backend tests passed, including the in-place update and the isolated sample-index
checks. Ruff, mypy, pip dependency checks, frontend ESLint, TypeScript, and the
production build passed. All seven shipped policy files were extracted to verify
that their visible text uses the new brand.

The real local app passed sign-in, Knowledge, and Agent flows at 1280 × 900 and
390 × 844 using an isolated fictional workspace. The desktop Knowledge follow-up
and mobile Agent source preview both opened on the expected evidence. At 390 px,
the layout had no horizontal overflow and the 28 px logo rendered without distortion.
At desktop sign-in the 40 px logo rendered at its intended size, and the favicon
was served as an icon. Decorative logo images use empty alternative text and
the logo-only home link retains its accessible name.

The 32-case offline BGE evaluation repeated the earlier retrieval precision and recall
and passed all 32 authorization-isolation checks. In the 13-case Gemini comparison,
all seven Knowledge cases got a supported answer or appropriate abstention. The
follow-ups sometimes added annual-leave details beyond the question. The saved ticket
summary identified the issue, assignee, requested reset, and deadline for access.

Four of five Agent requests completed with expected outcomes in the matched run.
The remaining case selected the summary tool and then received an upstream HTTP 503.
It returned a ticket-cited answer on an isolated retry. The retry phrased the access
deadline as a deadline for the reset. Gemini `gemini-3.5-flash-lite` remains the
configured provider. The pilot stays disabled by default. This is a small synthetic
evaluation, with no independent human review.

One shorter browser device-loss question abstained after the Agent answer failed
reference validation. Direct BGE retrieval for the same wording ranked the correct
security section first, while a fuller Agent question returned the two-hour rule
and the required reporting details with a valid citation. The Agent's internal
search wording was unavailable, so the single failure does not establish a retrieval
regression. The evidence check stayed in place.
