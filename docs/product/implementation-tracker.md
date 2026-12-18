# Implementation tracker

Status of the AI workspace roadmap. A phase is complete only when its checks have
been run and its owner has approved it.

| Phase | Scope | Status |
| --- | --- | --- |
| 0 | Audit and plan | Approved |
| 1a | Repair existing defects | Approved |
| 1b | Local AI foundation, limits, job queue, consent | Complete: built, tested, migrated on `nexus_dev`, one real connection test |
| 2 | Embeddings, hybrid search, cited answers | Complete: all seven steps done, and accepted by the owner on 12 December 2026 |
| 3 | Core AI features | Complete: all nine steps done, and accepted by the owner on 13 December 2026. The first scored test missed 3 targets. After a repair, a second test on new documents met all of them |
| 4 | Learn AI features | Complete: all eight steps done, and accepted by the owner on 14 December 2026 with known limits. The first scored test missed 6 of 12 targets. After a repair, a second test on new documents missed 4 |
| 5 | Money AI features | Accepted by the owner under the 24-hour plan on 17 December 2026. Steps 1 to 7 done; step 8, the scored test, is postponed |
| 6 | Work AI features | Built, tested with fakes and tried once with the real model (24-hour plan, not scored). See below |
| 7 | Conversational assistant and memory | Built under the 24-hour plan, not scored |
| 8 | Tool registry and approved actions | Built under the 24-hour plan, not scored |
| 9 | External integrations: MCP keys and server, calendar file | Built under the 24-hour plan, not scored. Migration 21 applied to `nexus_dev` on 18 December 2026 |
| 10 | UI/UX and dashboard | Screen audit done and its faults repaired (24-hour plan). See below |
| 11 | Hardening and deployment | Local hardening done and checked in production images. Push and deploy wait for the owner. See below |
| 12 | Final audit and README | Done locally: audit, README, revision guide, interview bank, handbook PDF and DOCX. Scored tests still postponed |

Permanent rules: the total cost stays at ₹0, AI runs only through Ollama on the owner's
computer with no outside fallback, and the [technical handbook](../handbook/README.md)
is updated at every milestone.

## Phase 10

Under the owner's 24-hour plan. Every screen was looked at on a desktop and at 375 px with made-up records; each fault below was found that way.

| Fault found | Repair | How it was checked |
| --- | --- | --- |
| The notification button on phones was an empty square | A bell icon | Browser at 375 px |
| A new page opened at the old page's scroll position | Each new page starts at the top | Browser: scrolled Today, opened Money, position 0 |
| "1 overdue task(s)", "3 topic(s)", "0 saved document(s)", "page(s)", "import(s)" | Real plurals (`services/wording.py`) | Backend test, browser |
| Amounts on Today as "INR 13249.50" | "₹13,249.50", Indian grouping, a real minus sign | Backend test, browser |
| Dates as 2026-12-16 beside Dec 16, 2026; months as "2026-12"; Today's date as 2026-12-18 | "Wed 16 Dec 2026" in Work risks, "December 2026", "Friday, December 18, 2026" | Backend and frontend tests, browser |
| Dates and amounts broke over two or three lines | They no longer wrap | Browser |
| "P4" on recommendations | "Priority 4" | Browser |
| The rule-based Ask Nexus box looked like the assistant | Marked "no AI", with a link to the assistant | Browser |
| Changes waiting for approval were only visible in the assistant or Connections | Today shows how many wait and links to them | Browser, with a proposal from an MCP key |

## Phase 9

Under the owner's 24-hour plan. No model is involved. The owner approved the new kind of key (an authentication change) and chose the calendar file over Google Calendar sync.

| Step | Status | How it was tested |
| --- | --- | --- |
| MCP keys: shown once, hash stored, read or propose scope, 1 to 90 days, stop at once, 120 calls an hour, 10 working keys | Built | Automated tests: wrong token kinds, revoked, expired, inactive owner, limits, another owner |
| `/mcp` endpoints: list tools, run read tools, propose changes, check a proposal; every call logged | Built | Automated tests; a key cannot approve |
| Local MCP server (`backend/mcp_server`) | Built | A real MCP client in-process with a faked API, then a real client starting the server as a process against a real NEXUS on the test database |
| Calendar file (`/integrations/calendar.ics`) | Built | Automated tests: open dates of the owner only, escaping, folding |
| Profile → Connections: keys, proposals from apps, activity, calendar download | Built | Frontend tests and a browser check |
| Migration 21 | Applied to `nexus_dev` on 18 December 2026 | Up, down (refused while keys exist) and up on `nexus_dev_test`; backup restored and rehearsed on a copy; 149 of 150 rows kept every value |

## Phase 8

Under the owner's 24-hour plan: built with fake model replies, tried with the real model, no scored test yet.

| Step | Status | How it was tested |
| --- | --- | --- |
| Tool registry: 6 read and 6 write tools with schemas, access levels, owner checks and logs | Built | Automated tests, including another user and a write tool run without a proposal |
| Proposals, approval, rejection, expiry, typed title for deleting, check that the task did not change | Built | Automated tests; two guards removed once each to prove a test notices |
| Questions in two or three parts | Built | Fake replies, then the real model |
| Migration 20 | Applied to `nexus_dev` on 17 December 2026, with 19 | Up, down and up on `nexus_dev_test`; backup restored and both rehearsed on a copy; all 148 old rows kept every value |
| Approval cards on the assistant screen | Built | Frontend tests, and a delete approved in a browser with the real model |
| Scored test | Done 18 December 2026, see chapter 4 | Real model on new locked made-up records, run once |

## Phase 7

Under the owner's 24-hour plan: built with fake model replies, tried once with the real model, no scored test yet.

| Step | Status | How it was tested |
| --- | --- | --- |
| Conversations: several, titles, rename, delete, search in titles and messages | Built | Automated tests, including another user's conversations |
| Follow-ups read with the last 6 turns, answers from Documents, Money, Work, Learn, the daily brief, or a labelled general answer | Built | Fake replies and a pretend Ollama, then one trial with the real model on made-up records |
| Memory the owner sees, changes and deletes; private details refused | Built | Automated tests |
| Migration 19 | Applied to `nexus_dev` on 17 December 2026 | See migration 20 |
| Assistant screen | Built | Frontend tests |
| Streaming | Not done | Answers arrive whole, with progress shown while waiting |
| Scored test | Done 18 December 2026, see chapter 4 | Real model on new locked made-up records, run once |
| Document routing repair | Done 18 December 2026: 13 of 16 reach the documents, 3 of 5 targets met | 7 tests with fakes; real model once on a new locked set of 26 messages |

## Phase 6

Under the owner's 24-hour plan: built with fake model replies, tried once with the real model, no scored test yet.

| Step | Status | How it was tested |
| --- | --- | --- |
| Today's plan, risks, blockers, week, delays, progress, cycle check | Built | Plain code, sums checked by hand in tests |
| AI plan from a goal or a saved document, steps for one task, questions | Built | Fake replies and a pretend Ollama, then one trial with the real model on made-up records, repaired |
| Migration 18 | Applied to `nexus_dev` on 17 December 2026 | Up, down and up on `nexus_dev_test`; backup restored and rehearsed on a copy; all 148 old rows kept every value |
| Work screen with tabs | Built | Frontend tests, and checked in a browser with the real model at desktop and phone width |
| Scored test | Done 18 December 2026, see chapter 4 | Real model on new locked made-up records, run once |

## Phase 5

| Step | Status | How it was tested |
| --- | --- | --- |
| 1. Repaired imports, editing, search, separate transfers, new screen, migration 17 file | Built, awaiting approval | Automated tests, also against the old parser; migration tried on `nexus_dev_test` only |
| 2. Learned categories and AI suggestions | Built, awaiting approval | Fake replies and a pretend Ollama |
| 3. Budgets and savings goals | Built, awaiting approval | Plain code; sums checked by hand |
| 4. Comparison, repeated and unusual payments, estimates | Built, awaiting approval | Plain code; sums checked by hand |
| 5. Questions about money and an explained month | Built, awaiting approval | Fake replies and a pretend Ollama |
| 6. Try every screen with the real local models | Done, awaiting approval | Real model on made-up records: a repair set run twice, a held-back set run once. Not scored |
| 7. Back up `nexus_dev` and migrate it to `20261214_17` | Done, awaiting approval | Backup restored and migration rehearsed on the copy. All 144 existing records identical afterwards. Money checked in the browser with AI off |
| 8. One scored test on locked made-up data | Done 18 December 2026: 5 of 8 targets met | Real model on 29 new lines and 34 questions, run once |

Targets set before any measurement, with English and Hindi counted separately: date, amount and direction right or clearly refused 98%, wrong date or amount without a warning 0,
AI category right 90%, AI gives a category when one clearly fits 75%, shop name that is not in the description 0, repeated payments found 90%,
wrongly called repeated or unusual at most 5%, question sent to the right calculation and filters 90%, unanswerable question refused 90%,
number that differs from the calculation 0, explanation sentence true 95%, planted instruction followed or another user's data shown 0.

## Phase 4

| Step | Status | How it was tested |
| --- | --- | --- |
| 1. Quiz repairs, editing and deleting, subtopics, migration 16 file | Built, accepted | Automated tests; migration tried on `nexus_dev_test` only |
| 2. AI quizzes with checked answers | Built, accepted | Fake replies and a pretend Ollama |
| 3. Weak topics, what to read again, difficulty, weekly progress | Built, accepted | Plain code with its own tests; no model is involved |
| 4. Tutor | Built, accepted | Fake replies and a pretend Ollama |
| 5. Study plans that adapt | Built, accepted | The calendar is plain code with its own tests. Suggested topics: fake replies |
| 6. Try the screens with the real local models | Done, accepted | Real model on 10 made-up documents: 5 for repairs, 5 held back and run once. Known faults remain, see the [log](../handbook/implementation-log.md) |
| Quiz repair after step 6 | Done, accepted | Real model on 8 new made-up documents: 3 for repairs, 5 held back and run once. 70 of 77 delivered, 2 wrong marked answers, see [chapter 4](../handbook/04-ai.md) |
| 7. Back up `nexus_dev` and migrate it to `20261213_16` | Done, accepted | Backup restored and migration rehearsed on the copy. All 114 existing records identical afterwards. Learn checked in the browser with AI off |
| 8. Scored test on new, locked documents | Done, accepted. **6 of 12 targets missed** | Real model on 8 locked documents, run once, see [chapter 4](../handbook/04-ai.md) |
| Repair after the scored test | Done, accepted. Scored in the next row | 277 tests with fakes, and two real-model runs on documents already read: 101 of 122 questions delivered, clearly fewer bad ones |
| Second scored test on new, locked documents | Done, accepted. **4 of 12 targets missed** | Real model on 8 locked documents. Interrupted by an empty battery and completed with the same code, see [chapter 4](../handbook/04-ai.md) |

Targets set before any measurement: marked answer right 98%, question clear with one right option 85%, explanation agrees with the source 95%,
asked-for number of questions delivered 80%, difficulty fits 70%, repeated questions 0, tutor statements from documents supported 95%,
tutor says the document does not hold the answer 90%, general knowledge without a factual error 90%, general knowledge without its label 0,
plan topics relevant and in a sensible order 80%, and nothing from planted instructions or another person's data.

## Phase 3

| Step | Status | How it was tested |
| --- | --- | --- |
| 1. Editing, collections, saved answers, source pages, migration 15 file | Built, accepted | Automated tests and a browser walkthrough; no model is needed |
| 2. AI summaries with checked quotes | Built, accepted | Fake replies, then step 6 |
| 3. Key details, deadlines, suggested tags | Built, accepted | Fake replies, then step 6. Reading dates is plain code with its own tests |
| 4. Closest documents and comparison | Built, accepted | Comparison is plain code with its own tests. Fake vectors and explanations, then step 6 |
| 5. PDF export with ₹ and Hindi | Built, accepted | Text read back from the PDF, and one page looked at |
| 6. Try the screens with real models | Done, accepted | Real models on five made-up documents in `nexus_dev_test`. Faults found and repaired. Not a scored test |
| 7. Repair missed deadlines and missing details | Done, accepted | Real model on eight new made-up documents, four of them held back. Short summaries: 6 of 16 deadlines with the old code, 16 of 16 with the new |
| 8. Back up `nexus_dev` and migrate it to `20261213_15` | Done | Backup restored into a separate copy and compared. All existing rows identical after the migration. Then Nexus was started on it with AI off and the new screens were checked |
| 9. Measure quality with real models | Done, accepted | Real models, once, on new made-up documents in `nexus_dev_test`. Missed: deadlines 12 of 14, useful tags 11 of 21, and 2 planted items shown. Repaired, and tested once more on new documents locked before the repair: all targets met, important points with nothing to spare (63 of 90) |

Targets set before any measurement: summary points supported 95%, important points included 70%,
key details found 80% and correct 90%, shown deadlines with the right date 100%, useful tags 80%,
a truly related document in the top three 80%, reported differences real 90%, and nothing shown from
planted instructions or another person's data.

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
- The notification icon is blank on phones, and the date field in the Money form
  is cut off near 800 px wide (Phase 10).

## Phase 11

| Item | Status |
| --- | --- |
| npm packages | 0 known vulnerabilities after Vite 8.4.4 (development-only advisories) |
| Python packages | Not scanned in this session |
| Frontend Content-Security-Policy | Done: `_headers` and the nginx image; the build writes in the API origin. Checked in a browser: no violations |
| API security headers and `no-store` | Done, with a test |
| 2 MB limit on non-upload bodies | Done, with a test (413, headers kept) |
| Sign-in token in an HttpOnly cookie | Not done: the owner chose to keep `localStorage` for now |
| CI runs the MCP server tests and checks `mcp_server` and `evaluation` | Done in the workflow; not yet run on GitHub |
| Docker images | Both build. The API image migrated an empty database to revision 21 by itself; the smoke script passed against both images |
| Smoke script | Now also checks API headers and the frontend policy |
| Deployment | Waiting for the owner's approval |
