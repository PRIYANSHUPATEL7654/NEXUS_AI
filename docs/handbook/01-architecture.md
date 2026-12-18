# 1. Architecture

## The big picture

Nexus AI has three parts: a React app in the browser, one Python API, and one
PostgreSQL database. Background work runs inside the API process.

```mermaid
flowchart LR
  U[Person] --> F[React app in the browser]
  F -- "HTTPS + JSON + JWT" --> A[FastAPI API]
  A -- SQLAlchemy --> D[(PostgreSQL)]
  A --> S[Upload folder]
  subgraph P[Same Python process]
    A
    W1[imports worker]
    W2[ai worker]
  end
  W1 --> D
  W2 --> D
  W1 --> O[Tesseract OCR]
  W2 -. "only on the owner's PC" .-> L[Ollama on 127.0.0.1]
```

**This is a modular monolith.** A monolith is one deployable program. "Modular"
means the code inside is still separated: each area has its own router file in
`backend/app/routers/` and its own logic in `backend/app/services/`. Microservices
would need several servers, network calls between them and more cost. One person's
project with a ₹0 budget gains nothing from that.

**Layers inside the backend**

| Layer | Folder | Job |
| --- | --- | --- |
| Routers | `app/routers/` | Receive HTTP, check the user, return JSON |
| Schemas | `app/*schemas.py` | Describe and validate input and output (Pydantic) |
| Services | `app/services/` | The actual rules: parsing, summaries, queue, limits |
| AI | `app/ai/` | The only code allowed to talk to a model |
| Models | `app/models.py` | Tables as Python classes (SQLAlchemy) |
| Migrations | `backend/alembic/versions/` | Ordered changes to the database structure |

## Life of one request

Example: opening the list of tasks.

```mermaid
sequenceDiagram
  participant B as Browser
  participant R as Router
  participant S as security.py
  participant D as PostgreSQL
  B->>R: GET /work/tasks + Authorization: Bearer token
  R->>S: get_current_active_user
  S->>S: check signature and expiry of the JWT
  S->>D: load the user by id
  R->>D: SELECT tasks WHERE user_id = this user
  D-->>R: rows
  R-->>B: JSON shaped by a Pydantic response model
```

FastAPI runs `get_current_active_user` before the route function because the route
declares it with `Depends(...)`. This is **dependency injection**: the function says
what it needs, and the framework supplies it. A route cannot forget the check
silently, because without it there is no `current_user` to filter by.

## Life of an import (the most important workflow)

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as API
  participant D as PostgreSQL
  participant W as imports worker
  B->>A: POST /files/upload
  A->>A: check type, size, content, expansion limits
  A->>D: save file details (SHA-256 finds repeats)
  B->>A: POST /imports
  A->>D: ImportJob + BackgroundJob in ONE transaction
  A-->>B: 202 Accepted
  A->>W: wake up
  W->>D: claim the job with SKIP LOCKED
  W->>W: extract text, OCR if needed
  W->>D: awaiting_review
  B->>A: create a draft, edit it, approve it
  A->>D: final records
```

**Nothing extracted becomes a real record until the person approves it.** OCR and
parsing make mistakes, so a human check sits between extraction and saved data.

## Database

PostgreSQL has 39 application tables (counted from the models on 18 December 2026). The main relationships:

```mermaid
erDiagram
  users ||--|| user_profiles : has
  users ||--o{ files : uploads
  files ||--o{ import_jobs : "is processed by"
  import_jobs ||--o| knowledge_documents : becomes
  knowledge_documents ||--o{ knowledge_summaries : has
  knowledge_documents ||--o{ document_chunks : "split into"
  knowledge_documents ||--o{ document_details : "AI suggests"
  document_collections }o--o{ knowledge_documents : groups
  users ||--o{ saved_answers : keeps
  knowledge_documents |o--o{ learning_topics : "supports"
  learning_goals ||--o{ learning_topics : contains
  learning_topics ||--o{ quiz_questions : has
  quiz_questions ||--o{ quiz_attempts : "answered in"
  learning_topics ||--o{ tutor_messages : "talked about in"
  learning_goals ||--o| study_plans : "planned by"
  study_plans ||--o{ study_sessions : contains
  money_import_batches ||--o{ money_transaction_drafts : proposes
  money_import_batches |o--o{ money_transactions : creates
  users ||--o{ money_merchants : "teaches names"
  users ||--o{ money_budgets : limits
  users ||--o{ savings_goals : "saves for"
  work_plan_imports ||--o{ work_task_drafts : proposes
  work_projects ||--o{ work_tasks : contains
  users ||--o{ background_jobs : owns
  users ||--o{ ai_usage_events : owns
```

Ideas worth knowing:

- **Every user-owned table has `user_id`.** Queries filter by it, so another person's
  record answers 404, the same as a record that does not exist.
- **`ON DELETE CASCADE`** removes a user's rows when the account is deleted.
  Uploaded files on disk are deleted by the application.
- **`rate_limit_counters` has no link to users.** It counts attempts from people who
  may not have an account.
- **Money uses `NUMERIC` in the database and `Decimal` in Python.** Floating point cannot
  store 0.1 exactly, so sums of money would drift.
- **`JSONB`** stores small flexible values, such as preferences and job payloads.

Migrations are numbered by date. Revision `20261212_13` adds background jobs,
AI usage, rate-limit counters and the two consent columns. It only adds things, so
existing rows are untouched. It was tested on a disposable database by going up,
down and up again with 50 synthetic users, and comparing every older column.

Revision `20261212_14` turns on the `vector` extension and adds `document_chunks`: each
passage with its page, a word index that PostgreSQL keeps up to date, and an optional vector.
It passed the same up, down and up test. It is applied to `nexus_dev`.

Revision `20261213_15` adds four tables (details, collections, their documents, saved answers) and one
optional column on summaries. It deletes nothing. It passed the up, down and up test on the disposable
database and is applied to `nexus_dev`.

Revision `20261213_16` adds tutor messages, study plans and study sessions, question types with their source, and subtopics.
Existing rows keep every value, also old repeated questions. Going back is refused when new kinds of records exist, because the
old tables cannot hold them. It passed the up, down and up test with 120 old questions, and is applied to `nexus_dev`.

Revision `20261214_17` adds names with your decisions, budgets and savings goals, and notes on each transaction who chose its category and when it was
edited. It changes no existing row. Going back is refused while names, budgets or goals exist. It was tested from 16 on a disposable database with 40 transactions
and 2 drafts: up, refused, down and up again. It is applied to `nexus_dev`.

Revision `20261217_18` is for Work. Plans record where they came from (a document read by rules, or local AI from a goal,
a document or one task), the goal, risks, and the task that steps belong to. Drafts get their place in the plan, a milestone,
the earlier drafts they need, the quote they come from and where their date comes from. Tasks get a milestone. It only adds
columns with defaults, so no existing row changes. Going back is refused while AI plans or milestones exist. It was tested
up, down and up on `nexus_dev_test`, and applied to `nexus_dev` on 17 December 2026.

Revision `20261218_19` is for the assistant. It adds three new tables: conversations, their messages, and memory entries.
It changes no existing table. Going back is refused while any conversation or memory entry exists. It was tested up, down and up
on `nexus_dev_test`, and applied to `nexus_dev` on 17 December 2026.

Revision `20261218_20` adds one table, `assistant_actions`: each change the assistant proposed, what it would change, the values it
started from, and what became of it. Going back is refused while any exists. Tested up, down and up on `nexus_dev_test`, and applied to `nexus_dev` on 17 December 2026.

The newest, `20261218_21`, adds the table `mcp_keys` (hashes of keys for outside apps, their scope and dates) and a column
`assistant_actions.mcp_key_id` that is empty for every existing row. Going back is refused while any key exists.
Tested up, down and up on `nexus_dev_test`, and applied to `nexus_dev` on 18 December 2026.
**Production has not been migrated.**

## API overview

139 paths, documented automatically at `/docs` by FastAPI.

| Group | Examples | Purpose |
| --- | --- | --- |
| `/auth` | `register`, `login`, `me` | Accounts and tokens |
| `/users`, `/profile` | `/profile/me` | Account and preferences |
| `/files`, `/imports` | `upload`, `{id}/retry` | Shared file pipeline |
| `/knowledge` | `documents`, `documents/{id}/compare/{other}`, `collections`, `answers`, `summaries/{id}/pdf` | Core documents |
| `/learn` | `goals/{id}/results`, `goals/{id}/plan/change`, `topics/{id}/quiz/generate`, `topics/{id}/messages` | Learning |
| `/money` | `transactions`, `imports/{id}/approve`, `budgets`, `goals`, `findings`, `merchants` | Money |
| `/work` | `projects`, `tasks`, `imports/from-job/{id}` | Work |
| `/intelligence` | `daily-brief`, `ask`, `search` | Rule-based answers |
| `/assistant` | `conversations`, `memory`, `tools`, `actions/{id}/approve` | Assistant, memory and approved changes |
| `/integrations` | `mcp-keys`, `mcp-keys/{id}/revoke`, `mcp-activity`, `calendar.ics` | Keys for outside apps, their log, the calendar file (signed in) |
| `/mcp` | `tools`, `tools/{name}/run`, `tools/{name}/propose`, `actions/{id}` | What an outside app may do with an MCP key, and nothing else |
| `/notifications` | `sync`, `unread-count` | In-app notices |
| `/ai` | `status`, `consent`, `documents/ask`, `documents/{id}/summary`, `topics/{id}/quiz`, `topics/{id}/tutor`, `goals/{id}/plan`, `money/categories`, `money/ask`, `jobs/{id}/cancel`, `usage` | Local AI |
| `/health` | `/health`, `/health/ready` | Is it running; is the database reachable |

Common status codes: 201 created, 202 accepted for background work, 401 not signed
in, 403 not allowed, 404 missing or someone else's, 409 conflicts with current
state, 422 invalid input, 429 too many requests, 503 not available now.

## Frontend

A single-page React app. The address after `#` selects the page (`#/money`), so any
static host can serve it without special rules. `src/api/client.ts` is the one place
that adds the token and turns errors into messages. The app is installable (a PWA)
through `manifest.webmanifest` and `sw.js`.

## Deployment

Configured, not deployed or checked as part of this work.

| Part | Where | Note |
| --- | --- | --- |
| API | Render, from `backend/Dockerfile` | Free plan sleeps when idle and has no lasting disk |
| Database | Neon PostgreSQL | Free plan suspends when idle |
| Frontend | Static hosting | Built by Vite |
| Checks | GitHub Actions | Runs tests against a temporary PostgreSQL |
| Local option | `compose.yaml` | All three parts in Docker |

Merging to `main` deploys automatically and runs migrations, so merging is treated
as a production change that needs the owner's approval. Local AI is refused on
hosted servers.
