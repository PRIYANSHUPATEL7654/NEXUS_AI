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
- anomaly detection and forecasting for reviewed Money data;
- richer learning paths and career preparation;
- customers, sales and support workflows for Work;
- external tools through least-privilege connectors;
- multimodal document/audio/video processing;
- team/organization roles only after single-user ownership remains reliable.

These items must not be pulled into the September 22, 2026 deadline build at
the cost of deployment stability, privacy or the final test gate.

### Found while checking Phase 3 with AI off

- Basic quizzes still split a sentence after "Rs." or "Dr.". This is planned for Phase 4.
- Collections that already had names differing only in capital letters are kept. Only new names and renames are checked.

### Found by the scored tests of Phase 3

- A planted note that does not clearly speak to an AI can still put a false deadline or amount among the suggestions.
- A real sentence that speaks about an AI reading "this page" may be skipped. Nexus says how many sentences were skipped.
- Cutting planted text applies to summaries and details. "Ask your documents" relies on its earlier checks.
- Short summaries include about two thirds of the important points.
- Numbers that are not money, places and companies are sometimes listed under the wrong kind.
