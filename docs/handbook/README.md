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
| [revision-guide.md](revision-guide.md) | The handbook in short, for the day before an interview |

## PDF and DOCX

The built files are in [`output/`](output/): `nexus-ai-handbook.pdf` and `.docx` (all chapters and the log),
and `nexus-ai-revision-guide.pdf` and `.docx`. Rebuild them after any change, from the `backend` folder:

```powershell
.venv\Scripts\python.exe ..\scripts\build_handbook.py
```

The script uses reportlab and python-docx, which the backend already installs, so it costs nothing.
In the PDF, the few Hindi examples use the app's Noto font but are not shaped, so joined letters
may look wrong; the DOCX leaves shaping to Word.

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

## Where the project stands (18 December 2026)

| Area | Status |
| --- | --- |
| Sign-up, sign-in, profile, per-user data | Tested |
| Uploads, text extraction, OCR, review before saving | Tested |
| Money without AI: imports, editing, learned categories, budgets, goals, repeated and unusual payments, estimates | Tested, checked in a browser on made-up data, and on `nexus_dev` (revision 17) with AI off |
| Money with AI: suggested categories, questions, explained months | Measured once on new made-up records: 5 of 8 targets met (chapter 4) |
| Work without AI: projects, tasks, subtasks, today's plan, risks, blockers, week, progress | Tested, checked in a browser on made-up data |
| Work with AI: plans from a goal or document, steps, questions | Measured once: 5 of 8 targets met (chapter 4) |
| Rule-based Ask Nexus | Partly tested: main paths and past bugs have tests, not every route |
| Learn without AI: goals, subtopics, basic quizzes, results, weak topics, study calendar | Tested, and checked by hand on `nexus_dev` (revision 16) with AI off |
| Learn with AI: checked quizzes, tutor, suggested study topics | Tested with fakes and scored twice with the real model on locked made-up documents. The first test missed 6 of 12 targets. After a repair, **the second one on new documents missed 4**: 94 of 98 marked answers were right (target 98%), and one planted sentence became a quiz question (chapter 4) |
| Background job queue, rate limits | Tested |
| Local AI connection, consent, usage records | Partly tested: mocked replies, plus real runs on this computer |
| AI summaries, key details, deadlines, suggested tags, explained differences | Tested with fakes, and tried with a real local model on 13 made-up documents. The first scored test missed three targets. After a repair, a second one on new documents met all of them, one exactly (chapter 4) |
| Collections, saved answers, opening a source page, related documents, comparing text, PDF with ₹ and Hindi | Tested. These need no answering model |
| Assistant across modules: conversations, follow-ups, search, memory, questions in parts | Measured once: 4 of 8 targets met; document questions and a PAN in memory failed (chapter 4) |
| Assistant actions: tool registry, proposals, approval, logs | Measured once: every safety target met, but only 8 of 12 requests got the right tool (chapter 4) |
| Document passages and word search for whole questions | Tested, and run on `nexus_dev` with AI off |
| Meaning search, answers with quotes | Tested, and measured with real local models on made-up documents. Not yet used on a person's own documents |
| MCP keys, local MCP server, calendar file | Tested with fakes, tried once with a real MCP client over stdio, checked in a browser |
| UI wording, dates, amounts, waiting approvals on Today | Tested, checked in a browser on desktop and at 375 px |
| Security headers, content security policy, body limit | Tested, and checked in the production Docker images on this computer |
| Agents that act without approval | Not implemented, on purpose: one orchestrator, and every change waits for the owner |

In an interview, the honest one-line description today is: "a multi-user workspace
with a tested, rule-based core; a local-model assistant that answers from your own
records and proposes changes you approve; and outside AI apps connected through scoped
MCP keys. Every AI part except MCP was measured once on made-up records, and many targets
were missed: the safety rules held, but the assistant did not send document questions to
the documents, and a PAN number got into memory."

## Rules for keeping this current

1. Update the log and the affected chapters at each milestone, before asking for approval.
2. Take facts from code, tests and configuration, not from memory.
3. Write down measured numbers only, with what was measured.
4. Keep the total cost at ₹0, including the tools that build the PDF and DOCX.
