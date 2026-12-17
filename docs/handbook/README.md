# Nexus AI technical handbook

This is the working source of the handbook. It grows after every milestone. The
PDF, the editable DOCX and the short revision guide are produced from it when the
project is complete, after a final audit against the code.

| File | What it teaches |
| --- | --- |
| [01-architecture.md](01-architecture.md) | How the parts fit together, the database, the API and deployment |
| [02-technologies.md](02-technologies.md) | Every technology in use: what, where, why, how, limits |
| [03-modules.md](03-modules.md) | Core, Learn, Money, Work and Intelligence, from click to database |
| [04-ai.md](04-ai.md) | Local AI: what is built, what is planned, and the ideas behind it |
| [05-reliability-and-security.md](05-reliability-and-security.md) | Failures, recovery, limits, security, privacy and cost |
| [06-interview-questions.md](06-interview-questions.md) | Questions with answers based on this project |
| [implementation-log.md](implementation-log.md) | Decisions, problems and measured results, by phase |

## Status labels

Every feature carries one of these. A planned feature is never described as done.

| Label | Meaning |
| --- | --- |
| **Tested** | In the code and covered by automated tests |
| **Tested with fakes** | In the code, and tested only with fake vectors and model replies. Quality with a real model is unknown |
| **Measured** | Run with the real local models on made-up documents, with the score written down |
| **Checked on saved replies** | Real replies were stored, then passed through newer code. The model was not asked again |
| **Partly tested** | In the code, but some important behaviour has not been tried |
| **Planned** | Agreed for a later phase; no code exists |
| **Not implemented** | No code exists and no phase has started it |

## Where the project stands (17 December 2026)

| Area | Status |
| --- | --- |
| Sign-up, sign-in, profile, per-user data | Tested |
| Uploads, text extraction, OCR, review before saving | Tested |
| Money without AI: imports, editing, learned categories, budgets, goals, repeated and unusual payments, estimates | Tested, checked in a browser on made-up data, and on `nexus_dev` (revision 17) with AI off |
| Money with AI: suggested categories, questions, explained months | Tested with fakes and tried with the real model on made-up records. Not scored |
| Work without AI: projects, tasks, subtasks, today's plan, risks, blockers, week, progress | Tested, checked in a browser on made-up data |
| Work with AI: plans from a goal or document, steps, questions | Tested with fakes and tried once with the real model. Not scored |
| Rule-based Ask Nexus | Partly tested: main paths and past bugs have tests, not every route |
| Learn without AI: goals, subtopics, basic quizzes, results, weak topics, study calendar | Tested, and checked by hand on `nexus_dev` (revision 16) with AI off |
| Learn with AI: checked quizzes, tutor, suggested study topics | Tested with fakes and scored twice with the real model on locked made-up documents. The first test missed 6 of 12 targets. After a repair, **the second one on new documents missed 4**: 94 of 98 marked answers were right (target 98%), and one planted sentence became a quiz question (chapter 4) |
| Background job queue, rate limits | Tested |
| Local AI connection, consent, usage records | Partly tested: mocked replies, plus real runs on this computer |
| AI summaries, key details, deadlines, suggested tags, explained differences | Tested with fakes, and tried with a real local model on 13 made-up documents. The first scored test missed three targets. After a repair, a second one on new documents met all of them, one exactly (chapter 4) |
| Collections, saved answers, opening a source page, related documents, comparing text, PDF with ₹ and Hindi | Tested. These need no answering model |
| Assistant across modules: conversations, follow-ups, search, memory, questions in parts | Tested with fakes and tried with the real model. Not scored |
| Assistant actions: tool registry, proposals, approval, logs | Tested with fakes, tried with the real model and checked in a browser. Not scored |
| Document passages and word search for whole questions | Tested, and run on `nexus_dev` with AI off |
| Meaning search, answers with quotes | Tested, and measured with real local models on made-up documents. Not yet used on a person's own documents |
| Agent, tool calling by a model, memory | Planned (Phases 7 and 8) |

In an interview, the honest one-line description today is: "a multi-user workspace
with a tested, rule-based core, and document questions answered with checked quotes,
measured with a local model on small sets of made-up documents."

## Rules for keeping this current

1. Update the log and the affected chapters at each milestone, before asking for approval.
2. Take facts from code, tests and configuration, not from memory.
3. Write down measured numbers only, with what was measured.
4. Keep the total cost at ₹0, including the tools that build the PDF and DOCX.
