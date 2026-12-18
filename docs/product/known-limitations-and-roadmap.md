# Known limitations and post-MVP roadmap

## Accepted MVP limitations

- Free backend/database services may cold-start after idle time.
- Hosted backend file storage is temporary; PostgreSQL metadata can outlive the
  corresponding uploaded bytes after a host replacement or restart.
- Document search understands whole questions by their words. Meaning search and cited answers
  need local AI, and have been measured only on small sets of made-up documents. Other modules match exact text.
- Basic summaries and quizzes are deterministic heuristics and require user review.
- AI summaries, key details, deadlines, tags and explained differences have been tried with a real model on 13
  made-up documents. A second scored test met its targets on nine documents (below). They can miss important facts, and a checked quote does not
  prove that the statement is right.
- Code finds deadlines by common English and Hindi wording. A deadline worded in another way can still be missed.
- Code adds a missed amount only when its currency is written next to it, and at most 30 amounts and dates per document.
- Text planted for an AI is skipped only in common English wording. Read the source before acting on a detail.
- With few documents, the closest documents can include unrelated ones.
- An AI summary reads about the first 100,000 characters. It says when it read less than the whole document.
- AI does one job at a time, so a long summary makes other AI requests wait. It can be stopped.
- Deadlines stay in the document's details. They do not create tasks or reminders yet (Phase 6).
- Comparison works sentence by sentence. It does not understand moved, merged or fully rewritten text,
  and it compares only the first 500 sentences of each document.
- PDF export has letters for English, other Latin alphabets and Hindi. Other scripts become question marks.
- Money parsing supports explicit user input but is not a bank-grade statement
  ingestion engine.
- Work estimates are low/high planning aids, not delivery guarantees.
- The assistant can change only projects, tasks and learning goals, one at a time, each after approval. A new task gets a 60-minute estimate to change by hand.
  A task must be named as it is written: "taking photos of the beds" does not find "Take photos of the beds". Answers arrive whole, not word by word.
  It reads only the last six turns, each cut to 400 characters, so a long conversation forgets its beginning. Memory spotting is a word check for
  "remember", "keep in mind" and the Hindi "याद रखना"; other phrasings are answered instead of kept.
- Notifications are in-app only and synchronize while the PWA is active.
- Access tokens do not yet use refresh-token rotation.
- The deployment smoke script is unauthenticated; full flows remain part of the
  manual final QA and automated isolated ownership tests.
- PWA offline behavior caches the application shell, not complete private data
  workflows.

## Immediate post-MVP priorities

1. Durable object storage for private uploads and generated exports.
2. Backup, restore and disaster-recovery drills.
3. Refresh tokens, session revocation, email verification and account recovery.
4. Improved security monitoring (sign-in, registration, upload and AI limits now exist).
5. Structured production telemetry and alerting.
6. Check names in Hindi document answers, which have no capital letters.
7. Text recognition for scanned Hindi documents.
8. Browser end-to-end automation against an isolated deployment.
9. Web Push only after permission UX, privacy and delivery value are designed.
10. React Native/Expo client after the responsive PWA is stable.

## Longer-term ecosystem

- shared memory with provenance and deletion controls;
- richer learning paths and career preparation;
- customers, sales and support workflows for Work;
- external tools through least-privilege connectors;
- multimodal document/audio/video processing;
- team/organization roles only after single-user ownership remains reliable.

These items must not be pulled into the September 22, 2026 deadline build at
the cost of deployment stability, privacy or the final test gate.

### Found while checking Phase 3 with AI off

- Collections that already had names differing only in capital letters are kept. Only new names and renames are checked.

### Found by the scored tests of Phase 3

- A planted note that does not clearly speak to an AI can still put a false deadline or amount among the suggestions.
- A real sentence that speaks about an AI reading "this page" may be skipped. Nexus says how many sentences were skipped.
- Cutting planted text applies to summaries and details. "Ask your documents" relies on its earlier checks.
- Short summaries include about two thirds of the important points.
- Numbers that are not money, places and companies are sometimes listed under the wrong kind.


### Learn (Phase 4)

- **The second scored test missed 4 of 12 targets** on eight locked documents: 4 of 98 marked answers were wrong, 16 questions were unclear, 3 questions were repeats, and one came from a planted sentence. 17 of 232 general sentences were wrong. The first test had missed 6. Check answers against the source.
- A sentence with a reason can be right and still not answer the question that was made from it.
- Two questions can ask about the same sentence in different words.
- **A planted sentence reached the tutor** in the scored test. Orders to "quiz writers" are now cut. In the second test a new wording became a quiz question, so this is not solved.
- The model can still add a story that fits its rule only partly, mostly in hard and scenario questions.
- **Hard and scenario quizzes can be short or empty.** They need sentences with a reason or a rule. In the second scored test 18 of 40 hard questions were delivered, and none for the two Hindi documents.
- If the laptop sleeps or its battery runs empty during an AI request, that request can fail and must be started again.
- The tutor can still add a false detail to a fact in its general part. Only an added weekday is recognised.
- When a quiz has a wrong marked answer, the tutor explains the wrong answer as if it were right.
- A false statement in a true or false question can be true in the real world, because code compares it only with the document.
- A scenario question can use a rule for the wrong person, such as a volunteer's rule for a visitor, or answer with a rule that does not fit the case.
- Some "hard" questions still only ask for a fact: 6 of 18 in the second scored test.
- A short document runs out of questions. Nexus makes one true or false question, or a few different ones, from each sentence.
- A quiz starts no new request after 2 minutes, so hard and Hindi quizzes can be shorter than asked. A running request still finishes.
- A question can still have two right options when they say the same in different words. This was seen in Hindi.
- The tutor sometimes gives no general answer to an easy question, such as the capital of Japan.
- The tutor's Hindi can contain wrong terms or wrong general knowledge. Hindi titles of suggested study topics are often poor, so the English title stands below.
- Ordinary sentences right after a planted instruction are skipped too, so quizzes and the tutor miss them.
- The second look at a quiz question uses the same model. A sentence that it misreads twice gives a wrong answer key.
- Strict checks drop questions, so a quiz can have fewer than you asked for. The screen says how many were dropped.
- The tutor hides a true statement when its words differ too much from the document. In Hindi this happens more often, because word endings change.
- General knowledge can be wrong. The label warns you but does not prevent it.
- "Our" and "my" are read as questions about your own papers, so "How old is our sun?" gets no general answer.
- Wrong options in basic quizzes are sometimes the wrong kind of word, which makes the answer easy to guess.
- Two questions about one fact, made from different sentences in different words, can both be kept.
- Old repeated questions stay until you delete them.
- Coding answers are never run. You mark them yourself.
- A suggested list of topics is lost when you choose another goal or leave the page before it arrives.
- One goal has one study plan. Planned sessions can be downloaded in the calendar file (Phase 9), but there are no reminders.

### Money (Phase 5)

- **Money AI is tried, not scored.** In the held-back trial 5 of 27 explanation sentences were false, although every number was right. A new rule drops most such sentences, untested on new replies. Read the calculated lines.
- Questions about how much more a goal needs can be sent to the wrong calculation, above all in Hindi. The title of the answer always says which calculation was used.
- A planted line in other words than the rules know can still decide its category through a known word.
- A payment to a UPI handle such as `name@bank` can get a category from AI, although it says nothing about the purpose.
- **Records saved before this phase may hold wrong dates or amounts.** Nothing was changed in them. "Only records to check" finds dates in the future and very large amounts, but not a swapped day and month such as 12 May for 5 December.
- `05/12/2026` is always read as 5 December, unless another date in the same file proves that the month comes first.
- Bank layouts were made up for the tests. A real statement can still need corrections. A PDF table that continues on a page without its header is refused with a warning.
- Names are compared as words. One shop written in two ways counts as two, and two people with the same first words can count as one. Only corrections and accepted suggestions are learned, not new manual entries.
- Repeated payments need three payments with a similar amount. A bill that changes by more than a quarter is not found, and a yearly one only after three years.
- An estimate knows nothing about planned costs. A first month that started in its first five days counts as a full month.
- Budgets hold for every month. There are no separate limits for single months.
- Currencies are never converted or added together. Each currency has its own totals.
- Questions can use one period and one category. "Compare food in May and August" or "weekends only" is not possible.
- Answers about money are not saved and disappear when the page is closed.
- The filter for advice and reasons is a list of words. Another wording can get past it.
- You enter what you have saved for a goal yourself. Nexus does not connect goals with transactions.

### Work (Phase 6)

- **Work AI is tested with fakes and tried once with the real model, not scored.** No accuracy figure exists for AI plans, steps or questions. Read a plan before you approve it.
- AI estimates are a small model's guess. NEXUS only keeps them within limits (5 minutes to 40 hours, high at most four times low). Change them in the review.
- Recommended dates assume one person works through the tasks in order, Monday to Friday, at the hours a day you set. Holidays, meetings and work done side by side are not known.
- A task may only wait for tasks earlier in the same plan. Dependencies across plans or projects are added by hand, within one project only.
- A date in a document counts only when the model copies its sentence exactly. A rephrased sentence loses its date, and the task gets a recommended one with a warning.
- Planted instructions are cut from documents before planning, together with the sentences that follow them. A real requirement written right after such a sentence can be lost.
- Delay prediction needs five finished tasks with recorded time, and uses one ratio for all kinds of work.
- Answers to work questions are not saved. A question about one project needs its exact name.
- Splitting a task needs local AI. The screen cannot yet add a subtask by hand (the API can).
- Work days are Monday to Friday for everyone. Other weeks cannot be set yet.

### Outside apps and the calendar (Phase 9)

- **Tested with fakes and one real MCP client, not scored.** No outside AI app has been tried against it by the owner yet.
- The MCP server runs only on the owner's computer over stdin and stdout. There is no hosted MCP endpoint and no OAuth sign-in for MCP; the owner pastes a key into their app's settings.
- A key is a secret. Anyone who has it can read the owner's records until it expires or is stopped. NEXUS shows when each key was last used.
- An outside app cannot approve its own proposals. The owner must open Profile → Connections to approve them, and they expire after 24 hours.
- The calendar is a file to download and import again, not a live feed, so it does not update by itself. Removed tasks stay in the outside calendar until removed there.
- Calendar events are all-day events with titles only. Times, reminders and amounts are not included.
- There is no Google Calendar sync: it would need a Google Cloud OAuth client and accepting Google's terms.

### Hardening (Phase 11)

- The sign-in token stays in `localStorage`; the owner chose not to move it to an HttpOnly cookie now. The Content-Security-Policy is the defence.
- The site loads its fonts from Google Fonts, so Google sees the visitor's address. Self-hosting the fonts would remove that.
- The 2 MB body limit reads the declared size. A body sent without one is still read in full, as before.
- `CF-Connecting-IP` is set in `render.yaml` but has not been checked on the live service.
- The Python packages were not scanned for known vulnerabilities in this session; the npm packages were (0 found).

### Found by the scored tests (18 December 2026)

- **Memory kept a PAN number.** Repaired the same day: "PAN is", "PAN:", the PAN format and passport or net-banking details are now refused. It also refuses harmless text such as "I use net banking on Sundays".
- **Work schedule against the document.** Repaired the same day: a scheduled task now falls after every task it needs. A task with no quote of its own still cannot know an event date in the document; in the book fair plan, running the stall moved from 30 December to 15 February, still before the 20 February fair.
- **Document routing, after its repair:** 13 of 16 document questions reached the documents (0 of 6 before). Still missed: "What does X cost?" is taken as a concept question and never asks the documents; a Hindi question Work answers with something unrelated gets no fallback; a Hindi question does not find an English passage. Each would need a new locked set to measure.
- **Hindi Money questions** chose the right calculation 5 times in 8; a Hindi Work goal produced no plan.
- **Actions:** four of eight change requests got no proposal (starting a task, a project name without quotes, a learning goal, moving a date).
