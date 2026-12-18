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

**Purpose:** goals → topics → study, quiz, results → what to do next. Everything in this section works without AI. The AI parts
(checked quizzes, the tutor, suggested topics) are in [chapter 4](04-ai.md).

- A goal has topics, and a topic can have subtopics, one level deep. Each topic has a current and a target level from 0 to 100.
- **Skill gap** = target − current. You set these levels yourself. Quiz results are shown beside them and never change them.
- A topic is "mastered" only when the current level reaches the target. Before, it could be set to mastered at 0%.
- A topic can be linked to a Knowledge document, which its quiz is made from.

**Basic quizzes** (`quiz_generation.py`) are fill-in-the-blank:
1. Split the document into sentences, without cutting at "Rs." or "Dr.". Hindi works too.
2. From each sentence, remove one of the 80 most used words.
3. Offer three other words that are *not* in the sentence, as similar in form as possible.

One sentence gives one question, and a sentence that any question already uses is skipped. When nothing is left, Nexus says so.

**No repeated questions.** Each question gets a fingerprint, a hash of its words and answer. The database allows each fingerprint once per
topic, so two clicks at the same moment cannot add a pair. Near repeats are found by comparing words. "The fee in 2026" and "the fee in
2027" are different questions, because their numbers differ.

**Results** (`quiz_results.py`):

| Rule | Value | Why |
| --- | --- | --- |
| Which answers count | The first answer to each question | The right answer is shown afterwards, so a second try proves little |
| Weak topic | Fewer than 60% of the last 10 right, and at least 5 answers | With fewer answers Nexus says "not enough answers yet" |
| Next difficulty | One step up after 4 of the last 5 right, one down after 2 or fewer | Only answers at the present level count |
| What to read again | The source of each question whose latest answer was wrong | It links to the page |

**Study plan** (`study_schedule.py`) is date arithmetic, not AI:
- Topics get the study days evenly, in order. Each ends with a quiz.
- The last study day of each week is a checkpoint, when that week has at least three study days.
- A short revision comes 1, 3, 7 and 14 days after a topic, where there is room. This is called **spaced repetition**: meeting
  something again just before you forget it helps you keep it.
- Every study day adds up to exactly the minutes you chose. A plan that does not fit is refused with a reason.

**When the plan no longer fits.** Missed sessions, or a weak topic that is not planned again, lead to a *suggested* new calendar. You see it and
accept it, or not. Finished sessions never change. The screen sends back a signature of what it showed, so the server saves exactly that
calendar or asks you to look again.

## Money

**Purpose:** record income and expenses, then see where the money goes. Status: **tested**, the AI parts **tested with fakes**.

**The main rule:** code calculates every number. The model may only suggest a category, recognise what a question is about, and explain finished results (chapter 4).

**Flow:** upload or paste → read into **drafts** → correct → approve → transactions.

### Reading dates and amounts (`written_money.py`)

Text and bank files use the same rules, so a date means the same everywhere.

| Text | Read as | Rule |
| --- | --- | --- |
| `2026-12-05` | 5 December | Year first is always year, month, day |
| `05/12/2026` | 5 December, no warning | Day first, as in India |
| `12/25/2025` | 25 December, with a warning | It can only be month first |
| `28 Dec` on 14 December 2026 | 28 December **2025**, with a warning | Money notes look back |
| `UPI/123456789012/SWIGGY/450.00` | ₹450 | Long numbers are references, not amounts |
| `Rs 1.5 lakh`, `1k`, `₹६०` | 150,000, 1,000 and 60 | Indian words and Hindi digits |
| `Paid 3 coffees 450` | ₹450, with a warning | Several numbers could be the amount |
| `$20` in a rupee import | Refused | Saving it as ₹20 would be wrong |
| `Opening balance 5000` | Skipped, with a reason | It is not a payment |

**Bank files** (`money_file_parser.py`): the header row may stand in the first 25 rows, below the bank's name. `1.00 Dr` and `(500.00)` are money out. When one date in a file
can only be month first, the whole file is read that way, with a warning.

**Refuse or warn, never guess silently.** A skipped line gives a message. A wrong amount gives a wrong total.

**Duplicates** (`money_duplicates.py`): same day, amount and direction, then the same name or a description at least 80% similar. They are flagged, not deleted, because two
identical bus fares can both be real. The check runs again after every correction of a draft.

**Approving twice:** the batch row is locked while it is approved, so two quick clicks create the records once.

### One place for sums (`money_totals.py`)

The Money page, budgets, the daily brief and Ask Nexus use the same function. Before, two places added up separately and could differ.
**Transfers** are kept apart, because moving money to your own savings is neither income nor spending. Currencies are never added together.

### Categories that learn (`money_merchants.py`)

| Order | Source | Shown as |
| --- | --- | --- |
| 1 | Your earlier correction for this name | your rule |
| 2 | A known word, such as "petrol" or "किराया" | known word |
| 3 | Local AI, when you ask for it | AI suggestion |
| 4 | Nothing fits | unsure |

A **name** is what remains of a description without dates, amounts, long numbers and payment words: `UPI/998877/BLUE FERN/450` becomes `blue fern`. Correct one
entry and later entries with these words get your category. You can see and forget every remembered name.

### Budgets and goals (`money_budgets.py`)

| State | When |
| --- | --- |
| Over the limit | Spending is above it |
| Likely to go over | From day 8, when the estimate or the pace points above it |
| Nearly used | 80% is spent |
| On track | None of these |

With three finished months the estimate comes from them. Otherwise it is the pace: spent so far ÷ days so far × days in the month. A savings goal shows what is missing ÷ months left,
rounded up, so that the last month is not short.

### Findings (`money_patterns.py`)

| Finding | Rule | Why |
| --- | --- | --- |
| Repeated payment | Same name, amount within 25% of the middle one, a regular gap, at least 3 times | Two payments can be chance |
| Stopped | More than 10 days late (monthly) | Shown, but not counted in the monthly sum |
| Unusual | More than 3 times the middle of at least 5 earlier payments in the category | One large payment does not move a middle value (median) |
| Comparison | A running month against the **same days** of the month before | Half a month is always cheaper than a full one |
| Estimate for this month | Spent so far + what finished months still spent after this day | Uses your own habits |
| What you could save | Middle income − middle spending of finished months | No advice, only your records |

Estimates are a **range**, lowest to highest month, and need three finished months. With fewer, Nexus says "not enough history yet".

**Limits:** names are compared as words, so a shop that writes its name in two ways counts as two. A yearly payment is found only after three years. A wrongly read old entry stays wrong until you correct it.

## Work

**Purpose:** projects, tasks and subtasks, with plans that a person reviews before anything is saved.

Plain code, no AI (`work_insights.py`). Work days are Monday to Friday, and the person sets their hours a day (4 by default):

- **Today:** tasks that are open, not blocked and not waiting for an unfinished task, ranked by points: priority × 10, overdue +100
  (plus a day each, up to 30), due within 2 days +60, within 7 days +30, already started +15, and +5 for each task that waits for it.
  The highest go first until the day is full. The first one is always shown, even when it is longer than the day.
- **Deadline risk:** going through the dates from the earliest, NEXUS adds up all the work due by each date and compares it with the
  work days until then. A task is also at risk when it waits for a task that is due later, or is marked blocked and due within a week.
- **What holds work back:** tasks marked blocked, and unfinished tasks that others wait for, most waiting first.
- **Week:** tasks finished in the last 7 days, recorded time against the estimates of the same tasks, overdue and coming work.
- **Delays:** only after 5 finished tasks have recorded time. Then the middle ratio of real to estimated time stretches every
  remaining estimate. With fewer, NEXUS says that there is not enough history.
- **Progress:** finished work as a share of estimated minutes. A task with subtasks counts only through them, also in the old
  estimate and dashboard sums, so its own estimate is not counted twice.
- **Dependencies:** a change that would make a task wait for itself, through any number of tasks, is refused.

**Plan from a document** (`work_plan_parser.py`): lines that start with a bullet or
contain an action word ("build", "test", "deploy") become task drafts, at most 30.
"due", "deadline" or "by" followed by a date sets the due date.

**Estimates:** words such as "migrate" and "security" raise a complexity score from 1 to 5.
The score maps to 20, 45, 90, 180 or 300 minutes, and testing adds 30. The high estimate
is 1.6 times the low one. These are fixed rules, not learned from past work, and the
screen lists the assumptions.

**With local AI** (chapter 4): a plan from a goal or a saved document, steps for one task, and questions such as "What should I
work on today?". Every one ends as a draft or a list from code. Approving a plan is the only way it becomes tasks.

**Screen:** tabs for Today, Projects and tasks (subtasks shown under their task), Plans (review, AI plan, import, history) and Ask.

## Intelligence

**Purpose:** one view over all modules.

- **Daily brief:** counts and totals for today, in the user's own timezone.
- **Recommendations:** fixed rules, such as overdue tasks before skill gaps. Each shows its evidence.
- **Search:** `ILIKE '%text%'` across documents, topics, transactions, projects and tasks, then ranked: 5 points per word found in the title, 1 in the body. It needs the exact phrase, so "papers about planning" will not find "project plan". This box is still the old word match. Questions about documents go through the assistant instead, which uses passage word search and meaning search (Phases 2 and 3).
- **Assistant (Phase 7):** conversations kept per user, with titles, search, rename and delete. Local AI reads a message with the last six turns and the owner's memory,
  rewrites a follow-up such as "and last month?" into a complete question, and chooses which part of NEXUS answers: documents (checked quotes), money or work
  (lists made by code), learning progress or the daily brief (code only), or a general answer that is labelled as not coming from the person's records.
  "Remember that …" saves the person's own words to Memory without the model. Requests to change something are refused by code before the model sees them.
  Details are in chapter 4.
- **Actions (Phase 8):** "Mark the outline as done", "Add a task 'Call the plumber' to Home repairs by Friday" or "Delete the old draft" become a proposal card.
  Nothing changes until the owner presses Approve, or types the title for a delete. A joined question such as "What should I work on today and how much did I spend
  on food?" is answered in two parts. The tools are listed with their schemas at `GET /assistant/tools`; every proposal and its result at `GET /assistant/actions`.
- **Ask Nexus:** regular expressions place a question into one of five types, then a normal database query answers with a fixed sentence. It does not understand language. The Today page marks it "no AI" and links to the assistant.
- **Waiting for approval (Phase 10):** Today shows how many proposals from the assistant or from apps are waiting, with links to where they are approved.
- **Connections (Phase 9):** MCP keys for an AI app on the owner's computer, the changes such apps proposed, their activity, and the calendar file. Details are in chapter 4.
- **Wording (Phase 10):** `services/wording.py` writes counts ("1 task", "3 tasks"), dates ("Wed 16 Dec 2026") and amounts ("₹13,249.50", "−₹500.00") the same way everywhere.
- **Tools:** two lists. `/intelligence/tools` has eight read-only functions with checked parameters that a person can run. The assistant and MCP use a separate registry in `app/ai/tools.py`: six read tools and six write tools (create, update, complete or delete a task, create a project or learning goal). A write tool only ever makes a proposal for the owner to approve.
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
