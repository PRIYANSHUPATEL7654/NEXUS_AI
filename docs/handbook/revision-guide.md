# Nexus AI revision guide

A short version of the handbook, to read the day before an interview. Every fact comes from the
chapters it points to. If something here and a chapter disagree, the chapter wins.

## In one minute

Nexus AI is a personal workspace for documents, learning, money and work. One React app talks to
one FastAPI API with one PostgreSQL database. Every record belongs to one user, and every query
filters by that user.

AI runs only on the owner's computer, through Ollama. It is off on the hosted site, and there is no
cloud fallback, so the total cost is ₹0.

The rules behind every AI feature:
- Code calculates every number and date; the model only explains them.
- Every change waits for the owner's approval.
- One orchestrator, no agents acting on their own.

## The numbers to remember

| What | Value | Where |
| --- | --- | --- |
| API version | 0.21.0 | `backend/app/main.py` |
| Database revision | `20261218_21`, 21 migrations | `backend/alembic/versions/` |
| API paths / operations | 139 / 179 | OpenAPI at `/docs` |
| Tables | 39 | `backend/app/models.py` |
| Backend tests | 452, against a disposable database | `backend/tests/` |
| Frontend test groups | 11 | `frontend/scripts/test_frontend.mjs` |
| Answering model | `qwen3:4b-instruct`, 4.02 B parameters, 4-bit, 2.5 GB | Chapter 4 |
| Embedding model | `qwen3-embedding:0.6b`, 1,024 numbers per passage | Chapter 4 |
| Test laptop | 4 GB graphics card | Chapter 4 |

## Architecture (chapter 1)

**Request path**
- browser → CORS → security headers → router → `get_current_active_user` → a query filtered by `user_id` → Pydantic response.
- Another person's record gives 404, not 403, so its existence is not revealed.

**Imports**
- upload → checks on the extension, type and first bytes → extraction (OCR for images) → a draft → the owner reviews it → saved.
- Nothing from a file enters the records without review.

**Background jobs**
- A job table in PostgreSQL, claimed with `FOR UPDATE SKIP LOCKED`, so two workers never take the same job.
- Unfinished imports are marked failed at start-up.

**Hosting (all on free tiers)**
- The API runs in Docker on Render, the database on Neon, and the site on Cloudflare Pages.
- Merging to `main` runs CI, then deploys, and the container applies migrations at start-up.

## Search and answers from documents (chapter 4)

**Passages:** each document is cut into passages and indexed in two ways:
- full-text search, which matches words in any form;
- 1,024-number embeddings in pgvector, which match meaning.

**Combining the two searches (reciprocal rank fusion)**
- Each search gives a passage 1 / (60 + position) points, and the points are added.
- Only positions are used, because the two scores cannot be compared.

**Answers**
- The model must quote the passage.
- Code checks that every quote really is in the source, and drops the answer if not.
- A question that the documents cannot answer is declined.

**Measured on made-up documents (set 2)**
- The right passage was in the top five for 33 of 34 questions.
- 29 of 34 answerable questions were answered correctly (target 80%).
- 15 of 15 unanswerable questions were declined.
- All 30 quotes were real.
- No other person's data and no planted text was shown.

**The repair that mattered:** the question was moved after the documents. The small model had lost track of it when it came first.

## Other AI features (chapter 4)

| Feature | What the model does | What code does | Status |
| --- | --- | --- | --- |
| Summaries, key details, deadlines, tags | Reads one document | Checks that dates and details are in the text | Measured; second test met every target |
| Learn quizzes, tutor, study plans | Writes questions and explanations | Checks that the answer is in the source; drops repeats | Measured twice; second test missed 4 of 12 targets |
| Money categories, questions, explained months | Picks a category, phrases answers | Calculates every total; drops sentences with numbers it did not supply | Measured once: 5 of 8 targets met |
| Work plans | Drafts steps from a goal or document | Dates, estimates, saving only after approval | Measured once: 5 of 8 met; schedule dates can contradict the document |
| Assistant | Rewrites follow-ups, chooses which module answers | Lists, totals, memory saved word for word | Measured once: 4 of 8 met; document routing repaired, then 13 of 16 reached the documents |
| Actions | Fills a tool's parameters | Validates them, makes a proposal, applies it only after approval | Measured once: safety met, right tool 8 of 12 |

The Learn misses to remember:
- Marked answers were right in 96% of questions (target 98%).
- Clear questions with one right option: 84% (target 85%).
- Three repeated questions.
- One planted sentence became a quiz question.

## MCP (chapters 4 and 5)

- **Keys:** an outside AI app uses an `nxk_` key, not the sign-in token.
  - It is shown once and stored only as a SHA-256 hash.
  - Its scope is either "read" or "read and propose".
  - It lasts 1 to 90 days, can be stopped at once, and is limited to 120 calls an hour.
- **Server:** `python -m mcp_server.nexus_mcp` runs over stdio on the owner's computer and calls the Nexus API with the key.
  - Results are wrapped in `<nexus-data>` tags, so the app treats them as data, not instructions.
- **Limits:** a key can never approve a change. Proposals appear in Connections for the owner.
- **Calendar file:** an `.ics` file of due dates, study sessions and deadlines. It carries titles only, no amounts.

## Security (chapter 5)

**Sign-in**
- Passwords are hashed with Argon2.
- The JWT lasts 30 minutes.
- Failed sign-ins are limited per address and per account.

**Known weakness and its defence**
- The token is kept in `localStorage`.
- The defence is a strict Content-Security-Policy: scripts only from the site itself, calls only to its own API.
- The owner chose not to move the token to an HttpOnly cookie for now.

**API responses**
- `nosniff`, no framing, no referrer.
- `Cache-Control: no-store`, because they hold private records.
- Bodies over 2 MB, other than uploads, are refused.

**Prompt injection**
- Document text is wrapped and marked as data.
- Code checks quotes, so planted instructions cannot become answers.
- Writes need approval.
- Honest result: one planted sentence did get into a quiz.

**₹0**
- No paid service or billing.
- No cloud AI.
- If Ollama is off, AI stops safely.

## How quality is checked (chapter 5)

| Label | Meaning |
| --- | --- |
| Tested | Automated tests on the real database |
| Tested with fakes | Tests with fake model replies; real quality unknown |
| Measured | Real models on locked made-up documents, scored against targets set in advance |
| Tried once | One real run, read by hand, not scored |

Targets were never lowered to pass. Every miss is written down.

## Limits to admit (known limitations)

- Scored once on 18 December 2026, many targets were missed: Money 5 of 8 met, Work 5 of 8, the assistant 4 of 8, actions 3 of 5 (all safety targets met).
- Two code faults were found and repaired the same day: the private-detail check let a PAN number into memory, and the Work schedule dated tasks before tasks they need. The scores stay as measured.
- Document questions without the word "document" or "lease" did not reach the documents.
- The scores come from small sets of made-up documents. They do not predict results on real ones.
- The test laptop is near its memory limit.
- The Python packages have not been scanned for known vulnerabilities.
- The hosted site has no AI.
- Uploads on the free host are lost when it restarts.
- There is no account recovery or email check.
