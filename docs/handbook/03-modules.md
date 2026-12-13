# 3. Modules

Everything in this chapter is **rule-based**, except where it says "local AI". That
matters in an interview: call these features "deterministic" or "rule-based", not AI.

## Core (Knowledge)

**Purpose:** turn files into searchable documents with summaries.

**Flow:** choose a file → `POST /files/upload` → `POST /imports` with target
`knowledge` → the worker extracts text → review → save as a document → summarise →
export as PDF.

**Extraction** (`document_extraction.py`) picks a method by file type:

| Type | Method |
| --- | --- |
| PDF | pypdf reads each page. A page with fewer than 40 characters is drawn as an image and sent to OCR |
| PNG, JPG | OCR |
| DOCX | Paragraphs, then table rows |
| XLSX, CSV | Rows joined with `\|`, up to 20,000 filled rows |
| TXT, MD | Read as UTF-8 |

Why decide page by page? Many PDFs mix typed and scanned pages. Running OCR only where
it is needed is faster, and typed text is more accurate than OCR.

**Repeat uploads:** a SHA-256 hash of the content identifies the same file under any
name. Uploading it again returns the existing record with status 200 instead of 201.

**Search and questions:** saving a document also splits it into passages. The general search
shows exact matches first, then documents whose passages share words with the question. "Ask
your documents" on the Search page uses local AI; see [chapter 4](04-ai.md).

**Organising** (`routers/library.py`): title, description and tags can be edited. A document can be in several
collections, and deleting a collection keeps its documents. A useful answer can be saved. Before saving, the server finds
each quote in the document again and works out the title and page itself, so a changed request cannot store a false
source. Deleting a document deletes saved answers that quote it.

**Opening a source:** a source link opens the document at the right page and marks the quoted words. The
page is in the address. The quote is kept in memory, because addresses end up in browser history.

**Closest documents** (`related_documents` in `passages.py`): the average of a document's passage vectors stands for the
document, and the three nearest are shown. Without vectors, shared words are used. "Closest" is not a
promise: the nearest of three unrelated documents is still unrelated, and the screen says so.

**Comparing two documents** (`comparison.py`) needs no AI:
1. Split both texts into sentences, joining lines that a PDF wrapped.
2. Remove sentences that are the same in both.
3. Pair the rest when they share at least half of their words, best pairs first.
4. A pair with different numbers or months is a "numbers" change and comes first. Other changes are "wording", such as "allowed" and "not allowed".
5. Sentences without a partner are listed as only in one document.

Local AI can then explain the first six changes in a sentence each. It cannot add or remove a change.

**Basic summaries** (`summarization.py`, method `local_extractive_v1`) are *extractive*:
they select sentences from the document and never write new ones.
1. Split into sentences of at least 25 characters and ignore common words.
2. Count words. Frequent words are assumed to be important.
3. Score a sentence by adding its word scores, dividing by the square root of its length, and adding 15% for early sentences.
4. Keep the best 5, 12, 14 or 8, depending on the summary type, in original order.
5. For long documents, choose within blocks of 60 sentences first, then choose again.

It cannot invent facts, and the same input always gives the same output. It also
cannot rephrase or combine ideas, and it misses a key point that is stated only once.

## Learn

**Purpose:** goals → topics → progress → quizzes.

- A goal has topics. Each topic has a current and a target level from 0 to 100.
- **Skill gap** = target − current. The largest gap comes first in the revision queue.
- Each progress update is stored as a new entry, so history is kept.
- A topic can be linked to a Knowledge document, which its quiz is made from.

**Quizzes** (`quiz_generation.py`) are fill-in-the-blank. The generator takes the 80 most
frequent words of four or more letters, finds a sentence containing one, blanks it, and
offers three other keywords as wrong answers. Shuffling uses a seed computed from the
document, so results repeat exactly.

**Known limit:** generating again for the same topic adds the same questions again.

## Money

**Purpose:** record income and expenses, by hand or from pasted text and files.

**Flow:** upload → extract → parse into **drafts** → edit → approve → transactions.

**Files with columns** (`money_file_parser.py`): recognises headers such as
`narration`, `withdrawal` or `txn date`. Direction comes from debit and credit columns
first, then a type column, then the sign, and only then a guess from words.

**Free text** (`transaction_parser.py`): regular expressions find the amount, date and
category in lines like "Paid Rs 450 for lunch yesterday".

**Confidence** is a rule-based score for ordering the user's attention. It is *not* a
measured probability of being right. For text it starts at 0.55 and gains 0.20 for a
date, 0.20 for a known category and 0.05 for a clear verb.

**Duplicates** inside one import are found by a fingerprint (a hash of date, amount,
direction and cleaned description). Against saved transactions there are two steps: same date, amount and direction, then
descriptions at least 80% similar (`difflib`). A suspected duplicate is flagged for
the user, not deleted, because two identical bus fares on one day can both be real.

**Approving twice:** the batch row is locked while it is approved, so two quick clicks
create the records once.

## Work

**Purpose:** projects and tasks, including plans taken from documents.

**Plan from a document** (`work_plan_parser.py`): lines that start with a bullet or
contain an action word ("build", "test", "deploy") become task drafts, at most 30.
"due", "deadline" or "by" followed by a date sets the due date.

**Estimates:** words such as "migrate" and "security" raise a complexity score from 1 to 5.
The score maps to 20, 45, 90, 180 or 300 minutes, and testing adds 30. The high estimate
is 1.6 times the low one. These are fixed rules, not learned from past work, and the
screen lists the assumptions.

## Intelligence

**Purpose:** one view over all modules.

- **Daily brief:** counts and totals for today, in the user's own timezone.
- **Recommendations:** fixed rules, such as overdue tasks before skill gaps. Each shows its evidence.
- **Search:** `ILIKE '%text%'` across documents, topics, transactions, projects and tasks, then ranked: 5 points per word found in the title, 1 in the body. It needs the exact phrase, so "papers about planning" will not find "project plan". Phase 2 is meant to fix this.
- **Ask Nexus:** regular expressions place a question into one of five types, then a normal database query answers with a fixed sentence. It does not understand language.
- **Tools:** eight read-only functions with checked parameters. They are useful groundwork for Phase 8, but no model calls them today.
- **Notifications:** imports waiting or failed, and overdue tasks. A `dedupe_key` stops the same notice appearing twice.

## How the modules connect

```mermaid
flowchart TD
  F[Shared files and imports] --> K[Core documents]
  F --> M[Money drafts]
  F --> W[Work drafts]
  K --> Q[Learn topics and quizzes]
  K --> I[Intelligence]
  Q --> I
  M --> I
  W --> I
```

The same stored file can be used by several modules without uploading it again.
