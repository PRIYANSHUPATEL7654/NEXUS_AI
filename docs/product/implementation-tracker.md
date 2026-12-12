# Implementation tracker

Status of the AI workspace roadmap. A phase is complete only when its checks have
been run and its owner has approved it.

| Phase | Scope | Status |
| --- | --- | --- |
| 0 | Audit and plan | Approved |
| 1a | Repair existing defects | Approved |
| 1b | Local AI foundation, limits, job queue, consent | Complete: built, tested, migrated on `nexus_dev`, one real connection test |
| 2 | Embeddings, hybrid search, cited answers | Complete: all seven steps done, and accepted by the owner on 12 December 2026 |
| 3 | Core AI features | Not started |
| 4 | Learn AI features | Not started |
| 5 | Money AI features | Not started |
| 6 | Work AI features | Not started |
| 7 | Conversational assistant and memory | Not started |
| 8 | Tool calling and approved actions | Not started |
| 9 | External integrations | Not started |
| 10 | UI/UX and dashboard | Not started |
| 11 | Hardening and deployment | Not started |
| 12 | Final audit and README | Not started |

Permanent rules: the total cost stays at ₹0, AI runs only through Ollama on the owner's
computer with no outside fallback, and the [technical handbook](../handbook/README.md)
is updated at every milestone.

## Phase 2

| Step | Status | How it was tested |
| --- | --- | --- |
| 1. Passages, word search, migration file | Complete | Automated tests on `nexus_dev_test`; no model is involved |
| 2. Meaning search | Complete | Fake vectors in automated tests, then the real search model |
| 3. Answers with checked quotes | Complete | Fake replies in automated tests, then the real answering model. The last repair was checked only on saved replies |
| 4. "Ask your documents" screen | Complete | Component tests, and a browser walkthrough with a pretend Ollama. Not tried with a real model |
| 5. Migrate `nexus_dev` to `20261212_14` | Complete | Existing rows compared before and after |
| 6. Download the embedding model | Complete | File hashes compared with the registry |
| 7. Measure with real models | Complete | First run answered 11 of 47. After repairs, every target was met on new questions |

Figures and limits are in the [AI chapter](../handbook/04-ai.md). Production has not been migrated.

Nexus has run on `nexus_dev` with AI off. The three existing documents are split into passages.

## Phase 1b

Built, with tests in `test_registration_and_spreadsheets.py`, `test_jobs_and_limits.py`
and `test_local_ai.py`:

- New accounts use the browser's timezone, or `Asia/Kolkata` if it is unknown.
- Money refuses sheets with more than 20,000 filled rows, 100,000 rows or 200 columns.
- Limits on sign-in, registration, uploads and AI requests.
- Imports run from a PostgreSQL queue and recover after a restart.
- Local AI connection, off by default, with consent, limits and usage records.

`qwen3:4b-instruct` is downloaded and answered one invented prompt outside Nexus
and one connection test through it.

To verify on the first deployment: that
`CF-Connecting-IP` carries the visitor's address on Render.

## Phase 1a

Fixed, with regression tests in `backend/tests/test_regressions.py` and
`frontend/scripts/test_frontend.mjs`:

- Signed bank statements no longer swap income and expenses.
- Categories and Ask Nexus intents match words, not fragments of words.
- Required fields reject `null` with a validation error.
- A file can be uploaded again, imported into another module, and re-imported
  after a cancelled or failed import. Lost file content is restored.
- Imports interrupted by a restart are released and can be retried.
- Deleting an account also deletes its uploaded files.
- Money accepts `.txt` files; page markers are not read as transactions.
- Document search is not crowded out by other modules; `%` and `_` are literal.
- Overdue tasks, notifications and proposed dates use the user's timezone.
- The daily brief shows full counts. Learning goals list the most urgent first.
- Approving the same import twice at once creates records once.
- `/health/ready` reports whether the database is reachable.

- Uploads are refused when an Office file expands past 100 MB, a PDF has more
  than 300 pages or more than 50 pages needing OCR, or an image exceeds 40
  megapixels. Checked at upload and again before reading; tests are in
  `backend/tests/test_upload_limits.py`.

Checked in a browser on 2026-12-12 with synthetic data, on a migrated
development database: registration, Knowledge import with OCR, summaries, quiz
generation, Money and Work imports with review and approval, re-import after
cancelling, the upload limits, top-bar search, the skip link, notifications and
every page at 375 px wide.

Known and deferred:

- Ask Nexus finds records only by exact text (Phase 2).
- PDF export replaces characters such as the rupee sign (Phase 3).
- Repeated quiz generation inserts duplicate questions (Phase 4).
- The notification icon is blank on phones, and the date field in the Money form
  is cut off near 800 px wide (Phase 10).
