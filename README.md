# NEXUS AI

NEXUS AI is a unified, privacy-first personal AI ecosystem for Knowledge,
Learning, Money, Work and explainable cross-module Intelligence. It is one
responsive React PWA backed by one FastAPI API, PostgreSQL database, user
identity, file/import pipeline and ownership model.

## MVP checkpoint

```text
API version: 0.21.0
Alembic head: 20261218_21
Primary client: responsive installable React PWA
Payment requirement: none
```

## Modules

- **Today** - daily brief, explainable recommendations, quick actions and Ask
  Nexus.
- **Knowledge** - private files, extraction, search, summaries and PDF export.
- **Learn** - goals, topics, quizzes from your documents, weak topics, a tutor and study plans.
- **Money** - reviewed imports, categories that learn from you, budgets, savings goals,
  repeated and unusual payments, estimates, questions about your records and CSV export.
- **Work** - projects, tasks, document-to-plan drafts and low/high estimates.
- **Intelligence** - owned cross-module search and audited read-only tools.
- **Assistant** - conversations with a local model (Ollama) that answers from your
  own records with checked quotes, remembers what you ask it to, and proposes
  changes that happen only after you approve them.
- **Connections** - scoped MCP keys so an AI app on your computer can read your records or
  propose changes you approve, a local MCP server, and a calendar (.ics) file of your dates.
- **Notifications** - owned import-review, import-failure and overdue-task
  notices.

## Technology

- Python 3.13, FastAPI, SQLAlchemy, Alembic and PostgreSQL with pgvector
- Local AI only, through Ollama on the owner's computer (`qwen3:4b-instruct`,
  `qwen3-embedding:0.6b`); AI is off on hosted servers and there is no cloud fallback
- Model Context Protocol (MCP) server for local AI apps
- React 19, TypeScript and Vite
- JWT bearer authentication and Argon2 password hashing
- Docker and Docker Compose
- GitHub Actions CI
- Deployment-ready for a free-tier PostgreSQL provider, Docker web host and
  HTTPS static frontend host

## Local development

Detailed instructions: [`docs/setup/local-setup.md`](docs/setup/local-setup.md)

Backend:

```powershell
cd backend
uv sync --frozen
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
```

Frontend:

```powershell
cd frontend
npm ci
npm run dev
```

Open `http://localhost:5173`. API documentation is available at
`http://127.0.0.1:8000/docs`.

## Release checks

```powershell
cd backend
uv run python -m compileall app tests alembic\versions
uv run python ..\scripts\python_hygiene.py app tests alembic\versions mcp_server evaluation
uv run python -m unittest tests.test_contracts tests.test_services -v
uv run alembic heads

cd ..\frontend
npm run test
npm run typecheck
npm run build
```

The full PostgreSQL integration suite requires the guarded `TEST_DB_NAME`
described in the local setup document.

## Docker learning environment

```powershell
Copy-Item deploy\compose.env.example deploy\compose.env
# Edit deploy\compose.env locally and replace both placeholders.
docker compose --env-file deploy\compose.env up --build
```

Open `http://localhost:8080`. The API remains at `http://127.0.0.1:8000`.
`deploy/compose.env` is ignored by Git.

## Documentation

- [Architecture](docs/architecture/system-architecture.md)
- [Local setup](docs/setup/local-setup.md)
- [Free-tier deployment](docs/deployment/free-tier-deployment.md)
- [Operations and rollback](docs/deployment/operations-and-rollback.md)
- [Security and privacy](docs/security/security-and-privacy.md)
- [Final MVP QA](docs/testing/final-mvp-qa.md)
- [Demo and screenshot script](docs/product/demo-script.md)
- [Known limitations and roadmap](docs/product/known-limitations-and-roadmap.md)
- [Technical handbook](docs/handbook/README.md) and its
  [revision guide](docs/handbook/revision-guide.md)
- [Learning logs](docs/learning-log/)

## AI status, honestly

| Part | Status |
| --- | --- |
| Document answers with quotes, meaning search | Measured with the real local models on made-up documents |
| Learn quizzes and tutor | Measured twice; the second test missed 4 of 12 targets |
| Document summaries and deadlines | Measured; the second test met all targets |
| Money AI | Measured once: 5 of 8 targets met; Hindi questions weak |
| Work AI | Measured once: 5 of 8 targets met; code's schedule can put dates against the document |
| Assistant | Measured once: 4 of 8 targets met. After repairs: PAN numbers refused; 13 of 16 document questions reach the documents (3 of 5 routing targets met) |
| Approved actions | Measured once: every safety target met; right tool for 8 of 12 requests |
| MCP | Tested with fakes and tried once with a real client; not scored |

Every number and date is calculated by code; the model explains them. Every change
waits for the owner's approval. The total cost is ₹0. The full story is in the
[technical handbook](docs/handbook/README.md).

## Privacy and secret safety

Never commit `.env`, hosted connection strings, JWT secrets, uploaded private
files, financial exports, `node_modules`, `.venv` or build output. The GitHub
repository is intended to remain private during development. Platform secrets
belong only in the hosting provider or GitHub encrypted-secret interface.

## portfolio status

This repository is currently a private personal MVP and learning project.
