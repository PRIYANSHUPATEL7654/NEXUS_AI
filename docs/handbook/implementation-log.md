# Implementation log

Newest phase last. Numbers are results that were actually observed.

## Phase 0: audit (approved)

The existing project had a sound base: accounts, per-user data, upload → review →
approve, and 12 migrations. It had no language model, embeddings or vector search. "Ask
Nexus" matched keywords. Seventeen defects were recorded. Fixing them came before AI,
because AI built on wrong transactions gives wrong answers.

## Phase 1a: repairs (approved 12 December 2026)

| Problem | Cause | Change |
| --- | --- | --- |
| Signed bank files swapped income and expenses | Absolute value, then a guess from words | The sign decides when any amount is negative |
| "cola" became Transport | Searched for "ola" anywhere | Short keywords match whole words |
| Questions about PDFs answered with tasks | Keyword fragments | Word patterns; document requests first |
| `null` crashed updates | Allowed by validation, refused by the database | Rejected with a 422 |
| The same file could not be imported again | Repeat uploads returned an error | The existing file is returned and reused |
| Imports stuck after a restart | Work existed only in memory | Released at start-up (replaced by the queue in 1b) |
| Double approval created duplicates | No lock | Row lock |
| "Today" was wrong in India for part of the day | Server used UTC | The user's timezone |
| Small files could expand into huge work | No limits | 100 MB expanded, 300 pages, 50 OCR pages, 40 megapixels |

Result: 47 backend tests and 3 frontend groups passed.

## Phase 1b: local AI foundation (12 December 2026, awaiting approval)

The owner set a permanent ₹0 budget. The earlier plan for a cloud model and cloud file
storage was dropped in favour of Ollama on the owner's computer.

**Decisions**

| Decision | Alternative | Reason |
| --- | --- | --- |
| Queue in PostgreSQL | Redis, Celery | No extra service; job and data commit together |
| Sleep until work is due | Poll every second | Polling keeps a free database awake |
| Limits in PostgreSQL | Counters in memory | Memory is lost on restart |
| Count before checking | Check, then count | Simultaneous requests could slip through |
| Own small Ollama client | LangChain, `ollama` package | Full control of where text can go |
| Refuse text that is too long | Cut it silently | A cut could give a wrong answer without warning |
| AI refused on hosted servers | Tunnel to the PC | Would expose the PC |
| Refuse oversized Money sheets | Import the first part | A partial statement gives wrong totals |

**Problems found while building**

- *Anyone could fake their address.* Uvicorn trusted forwarding headers from everywhere.
  Nexus now ignores `X-Forwarded-For`, and only Render's configuration trusts its proxy.
- *Ollama can serve cloud models from a local address.* Checking the address was not
  enough, so the model itself is checked too.
- *The HTTP library logs each request.* It logs the address, not the text. A test
  confirms that document text does not reach the logs.

**Measured results**

- 102 backend tests and 4 frontend groups passed; type check and build passed.
- 20 jobs shared by 5 workers: each ran once.
- 20 simultaneous requests against a limit of 5: exactly 5 passed.
- Migration up, down and up with 50 synthetic users: compared data was identical.
- Real restart with a simulated dead worker: the import finished on attempt 2.
- Browser walkthrough with AI off: every page opened at 375 px wide without error
  messages or sideways scrolling. The AI panel was then checked against a pretend Ollama:
  one success after a retry, one clear failure.

**Not done or not verified**

- Nexus had not used a real model at this point. It did later; see below.
- Production has not been migrated. `nexus_dev` was migrated later; see below.
- The `CF-Connecting-IP` header has not been checked on a real Render deployment.
- Docker images were not rebuilt.

### First local model trial (12 December 2026)

- Chose `qwen3:4b-instruct` over 1.7B and 2B models for its instruction following.
- The digest on the registry matched the approved `0edcdef34593`. Ollama shows `6214d088d384`
  because it stores the approved manifest inside its own record. All file hashes matched.
- One invented prompt, run directly in Ollama: valid JSON, 19.1 tokens a second, 16.1 s in total
  including 10.0 s of loading. 66% of the model was on the graphics card.
- Three facts were right and one was invented (a manager the note did not name).
- The model was unloaded afterwards. The embedding model was downloaded later; see below.

### Local database migrated (12 December 2026)

- With the owner's approval, `nexus_dev` went from revision `20260912_12` to `20261212_13`.
  Production was not touched.
- A backup was saved outside the project first. It was read in full and its row counts
  matched the live database, but it was not restored into a test database.
- The command first checked the address, server, database name, revision and backup. It was
  written to stop if any check failed.
- Existing rows in all 20 data tables were identical before and after, compared by
  fingerprint. The three new tables were empty and no profile had AI consent.
- `alembic check` found no difference between the database and the code.

### First AI request through Nexus (12 December 2026)

- Ran on this computer against `nexus_dev`, with AI switched on for that run only, using a new
  synthetic account made through normal sign-up.
- Without consent the request was refused (403). With consent it was queued and answered.
- The model added 17 and 25 correctly on the first attempt: 137 tokens in, 8 out, 10.3 s for
  the model call including loading, about 12 s in total. It used 3.29 GiB, 66% on the graphics card.
- The usage record held no text. The result was cleared after it was read once.
- After consent was withdrawn, a new request was refused again. The model was unloaded.
- Rows that existed before were unchanged.
- This proves the connection, not the quality of answers about real documents. It used the
  API directly, not the browser panel.

## Phase 2, steps 1-4: document questions (12 December 2026)

**Built**

- Documents are split into passages with page numbers, and searched by words and, when local
  AI is allowed, by meaning.
- "Ask your documents" shows each fact with an exact quote and a link to its source.
- Migration `20261212_14`, `GET /ai/documents` and `POST /ai/documents/ask`. API version 0.14.0.
- Compose and CI use a PostgreSQL image that includes pgvector. Compose was edited, not run.

**Decisions**

- *Check quotes in code.* The first model trial invented a name in valid JSON, so structure alone
  is not trusted.
- *Keep word search separate from AI,* so the hosted site improves too.
- *Split old documents in a job, not in the migration.* A migration should be short and only
  change structure.
- *New Compose volume.* A different image sorts text differently, which can damage indexes in
  an existing volume. The old volume is not touched, but its data does not appear in the new one.
- *Ask for consent again,* because AI now reads documents.

**Problems found and solved**

- A document can contain a line that looks like a page marker. Markers now count only in order.
- Consent could be withdrawn while a batch was being prepared. A row lock closes that gap, with a test.
- Cancelled questions would have stayed in the job table. They are now cleared.
- PostgreSQL joins question words with AND, which finds almost nothing. Nexus uses OR and ranks.

**Measured results**

- 132 backend tests passed, 30 of them new. 5 frontend groups, type check and build passed.
- Migration 13, 14, 13, 14 with 50 synthetic users and documents: existing rows identical.
- Seven safeguards were broken on purpose in a copy. Tests caught all seven.
- Browser check with a pretend Ollama at 375 px and 1,280 px: one answer with its page and quote,
  one refusal, and an invented fact hidden. Every page opened without an alert or sideways scrolling.

**Not done or not verified**

- No real model was used, and no model was downloaded. Search and answer quality are unknown.
- `nexus_dev` was still on revision 13 at this point. It was migrated later; see below.
- The CI workflow, Docker images and the new Compose setup have not been run.

### Checks before migrating to revision 14 (12 December 2026)

- The owner accepted steps 1-4. Their status stays "tested with fakes" where a model is involved.
- `nexus_dev` was backed up outside the project, then **restored** into a temporary PostgreSQL
  container with no network and no volume, holding data only in memory. All 24 tables and 94 rows
  were identical. The container was removed. This is stronger than the revision 13 check, which
  only read the file and compared row counts.
- The guarded command passed its read-only checks, including that only revision 14 would run.
- A first attempt would have restored into `nexus_dev_test`. It was stopped before it wrote
  anything there, because the owner asked for that database to stay untouched.
- Revision 14 had not been run on `nexus_dev` at this point. See below.

### `nexus_dev` migrated to revision 14 (12 December 2026)

- Run with the owner's approval, through the guarded command that was reviewed. Production was not touched.
- All 93 existing rows in 23 tables matched the fingerprints recorded before the migration.
- `document_chunks` exists with its four indexes and is empty. pgvector 1.0.0 is enabled.
- `alembic check` found no difference between the database and the code.
- `nexus_dev_test`, the Docker volumes, the database container and uploaded files were unchanged.
- Not done yet: starting Nexus on the migrated database, which splits the three existing
  documents. No model was downloaded or run.

### First start on revision 14, with AI off (12 December 2026)

- One background job split the three existing documents into three passages. Each is exact source
  text, and none has a vector. A second start added nothing.
- Existing records were unchanged, except four expired rate-limit counters, which Nexus
  removes by design. Asking a question was refused because AI is off.
- **Problem found:** the general search hid a document when another had the same text, such as a
  scan and its PDF. One long document could also crowd out others. The rule that shows repeated text once
  suits AI answers but not a list of documents.
- **Fix:** the general search now takes the best passage of each document. A new test fails on
  the old code and passes on the new. 133 backend tests pass.
- **Lesson:** the tests used tidy examples. Saved data contained a case they had missed.
- The documents belong to an account whose password was not saved, so its search was checked
  read-only in code. Through the API, the second account saw none of them.

### Embedding model downloaded (12 December 2026)

- `qwen3-embedding:0.6b`, with the owner's approval. The registry digest matched the approved
  `ac6da0dfba84` before the download, and every file hash matched after it.
- 639 MB on disk, leaving 17.9 GiB free. Its vectors have 1,024 numbers, as the database expects.
- **Not run.** Its speed, memory use and search quality are unknown.

### First measurement with real models (12 December 2026)

- Run on this computer against `nexus_dev_test` with made-up documents. Cost: zero.
- **First run failed in practice:** 11 of 47 answerable questions were answered. No target had been set for this,
  which was a mistake in the plan. The test script also crashed while saving; the answers were recovered
  from the database, and it now saves after every question.
- **Cause:** the question stood before the documents. It now comes last.
- **Also repaired:** a real quote could support an unrelated statement; a reply could repeat itself
  until it reached the output limit; a written-out line break made a good quote fail.
- **Second run, new questions:** 29 of 34 answered correctly, 15 of 15 unanswerable declined, every target met.
- **Still wrong:** one answer gave a normal gym price as the price paid by a named person.
- 134 backend tests pass. Both models were unloaded and `nexus_dev_test` was emptied. `nexus_dev` was not used.
- Figures and limits are in the [AI chapter](04-ai.md).

### Wrong-name answers repaired (12 December 2026)

- An answer is hidden when it names someone or something its document never mentions. The first version also hid
  a correct answer containing "RAM", so abbreviations are skipped.
- Also repaired: a correct answer was hidden when the model ended its quote with a curly mark.
- Real models on `nexus_dev_test`: 24 new questions, all handled correctly, and the failing question 30 times,
  with both false claims hidden. Details and limits are in the [AI chapter](04-ai.md).
- 136 backend tests pass. The new tests fail when the name check is removed.
- Models unloaded, test database emptied, `nexus_dev` not used. Cost: zero.

### Phase 2 accepted (12 December 2026)

- The owner accepted all seven steps. The documents now separate real-model runs, fake-model tests and checks on saved replies.
- Raw files that existed only in a temporary folder were added to `backend/evaluation/results/`.
- `nexus_dev` is on revision 14. Production was not contacted or migrated.
