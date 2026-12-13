# 2. Technologies

Only things the project really uses are listed. Versions come from
`backend/uv.lock` and `frontend/package.json`. Everything is free to use.

## Backend

### Python 3.13
- **What and where:** the language of the whole backend.
- **Why:** strong libraries for documents, data and AI. Node.js could serve the API, but its document and AI tooling is weaker.
- **Limit:** one Python process runs Python code on one core at a time (the GIL). Reading files, the database and OCR mostly wait outside Python, so threads still help.

### FastAPI 0.141 (on Starlette 1.6)
- **What:** a web framework. Type hints on a function describe the request and response.
- **Where:** `app/main.py` and `app/routers/`.
- **How it works:** for each request it finds the route, runs its dependencies, validates input with Pydantic, calls the function and validates the output. Normal `def` routes run in a thread pool, so one slow database query does not stop other requests.
- **In and out:** HTTP in, JSON out, plus a generated API description at `/openapi.json`.
- **Alternatives:** Django brings an admin site and its own ORM, which is more than a JSON API needs. Flask needs add-ons for validation and documentation.

### Uvicorn 0.52
- **What:** the server that accepts network connections and passes them to FastAPI using the ASGI standard.
- **Where:** `backend/start.sh`.
- **Detail worth knowing:** behind a proxy it can trust forwarding headers. Trusting them from everywhere let a visitor fake their address, so Nexus now decides the visitor's address itself (chapter 5).

### Pydantic 2.13
- **What:** turns untrusted data into typed objects, or explains what is wrong.
- **Where:** request and response schemas, and **validation of AI output**.
- **Example:** `age: "thirty"` gives a 422 naming the field, before any database work.

### SQLAlchemy 2.0 and psycopg 3.3
- **What:** SQLAlchemy maps tables to classes and builds SQL. Psycopg is the driver that speaks PostgreSQL's protocol.
- **Why:** queries are parameterised, so text typed by a user is sent as a value, never as SQL. That prevents SQL injection.
- **How:** a `Session` collects changes and sends them in a transaction on `commit()`. The connection pool reuses connections; `pool_pre_ping` tests one before use, because free databases close idle ones.
- **Limit:** an ORM can hide slow queries. Queue and limit code uses explicit PostgreSQL features instead.

### Alembic 1.19
- **What:** version control for the database structure. Each file has `upgrade()` and `downgrade()`.
- **Why:** every database reaches the same structure by running the same steps.

### PostgreSQL 17
- **What:** the relational database.
- **Why:** links between users, documents, goals and transactions are the heart of the data. It also provides row locks, JSONB and, through an extension, vectors for Phase 2. One database replaces a separate queue and vector store.
- **Alternatives:** MongoDB makes these links harder to guarantee. SQLite allows only one writer and has no `SKIP LOCKED`.

### PyJWT 2.13, pwdlib 0.3 with Argon2
- **PyJWT** creates and checks signed tokens (chapter 5).
- **Argon2** is a slow, memory-heavy password hash. Slow is the point: checking one password is quick, guessing billions is not. Fast hashes such as SHA-256 are wrong for passwords.

### Document tools

| Library | Used for |
| --- | --- |
| pypdf 6.17 | Reading the text stored in a PDF and counting pages |
| pypdfium2 5.13 | Drawing a scanned PDF page as an image for OCR |
| pdfplumber 0.11 | Finding tables in PDF bank statements |
| python-docx 1.2 | Word files |
| openpyxl 3.1 | Excel files, streamed row by row |
| Pillow 12.3 | Opening images |
| pytesseract 0.3 + Tesseract | OCR: turning a picture of text into text (English only) |
| reportlab 5.0 | Creating PDF summaries |
| uharfbuzz 0.57 | Joining Hindi letters and vowel signs correctly in those PDFs |

**How OCR works:** Tesseract cleans the image, finds lines, then a small neural network
recognises character sequences. It is the only machine-learning model the app runs
today. Blurred scans and handwriting give poor results.

**The PDF font:** `app/assets/fonts/NotoSansDevanagari.ttf` is Google's free Noto font (642 KB, SIL Open
Font License, kept beside it). The built-in PDF fonts have neither ₹ nor Hindi, so both used to print as `?`. One
font covers Latin letters, ₹ and Hindi. Having the letters is not enough: Hindi vowel signs change place and shape
beside other letters, which is called *shaping* and needs uharfbuzz.

### pgvector
- **What:** a PostgreSQL extension that stores vectors and measures the distance between them. A small Python package of the same name connects it to SQLAlchemy and needs no other library.
- **Where:** `document_chunks.embedding`, searched in `services/passages.py`.
- **Why not a separate vector database:** one place for ownership, deletes and backups.
- **Limits:** the plain `postgres` Docker image lacks it, so Compose and CI use `pgvector/pgvector:pg17`. Compose also uses a new, empty volume, because the two images sort text differently. Neon lists the extension on its free plan; its PostgreSQL 17 support must be checked before deployment.

### PostgreSQL full-text search
- **What:** turns text into word stems with an index, so "parking" finds "park".
- **Limits:** it uses English rules. Hindi words match only in the same form.

### HTTPX 0.29
- **What:** an HTTP client. **Where:** `app/ai/ollama.py`, to call Ollama on this computer.
- **Why not the official `ollama` package or a framework such as LangChain:** two small calls are needed, and the safety settings (no proxy, no redirect, fixed address) must be under our control.

### Smaller ones
python-dateutil (dates in text), python-dotenv (local settings), python-multipart
(uploads), email-validator, tzdata (timezone rules), and **uv**, which installs the
exact versions in `uv.lock`.

## Frontend

### React 19
- **What:** builds the screen from components. When state changes, React works out what differs and updates only that part of the page.
- **Where:** `frontend/src/`. Only React and React DOM are runtime dependencies. There is no router, state or UI library, which keeps the build small: about 80 kB of JavaScript after compression.
- **Alternative:** Next.js adds server rendering, which a private app behind sign-in does not need.

### TypeScript 7
Finds mistakes before running, for example a missing field in an API response type.
Types disappear at build time, so the backend still validates everything.

### Vite 8
Serves the app during development and bundles it for production.

## Infrastructure
- **Docker** packages the API with Tesseract, so every machine runs the same thing. Development uses a separate PostgreSQL container bound to `127.0.0.1` only.
- **GitHub Actions** runs checks on each push, free for public repositories.
- **Render and Neon** are the configured free hosts.

## AI tools

| Item | Status |
| --- | --- |
| Ollama (runs models on this computer) | Connection tested with mocked replies and one real request |
| Language model | `qwen3:4b-instruct`, downloaded and tried once outside Nexus and once through it. Off by default: `AI_MODEL` is empty |
| Embedding model | `qwen3-embedding:0.6b` (639 MB, Apache 2.0, 1,024 numbers per text), measured on made-up documents; see [AI](04-ai.md). Off by default: `AI_EMBEDDING_MODEL` is empty |
| Paid AI services | Not used. A test fails if a known paid AI library is added |

## Testing tools
Python `unittest` with a real PostgreSQL test database, FastAPI's `TestClient`,
HTTPX `MockTransport` to imitate Ollama, and a small Node script that bundles and
checks frontend modules.
