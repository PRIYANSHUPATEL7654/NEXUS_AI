"""Turns a goal or a document into a draft work plan, splits one task into steps, and understands questions about work.

The model proposes titles, estimates and which earlier task each task needs. Code checks every reference and quote,
works out the dates, and saves only a draft. Nothing becomes a task until the owner approves the plan.
"""

import re
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select

from ..database import SessionLocal
from ..models import BackgroundJob, ImportJob, KnowledgeDocument, WorkPlanImport, WorkProject, WorkTask, WorkTaskDraft
from ..services import jobs
from ..services.work_insights import Workload, finish_days, hours, next_work_day, progress
from ..services.written_dates import deadlines_in, read_date
from .documents import contains
from .gateway import run_structured
from .planted import clean_passages
from .provider import AIError
from .reading import job_settings


MAX_TASKS = 30
MAX_MILESTONES = 5
SMALLEST, LARGEST = 5, 2400
PRIORITIES = {"high": 4, "medium": 3, "low": 2}
NOT_IN_DOCUMENT = "Suggested by AI; the document does not say this"
# Small models sometimes fill a field with a placeholder instead of a task.
EMPTY_TITLES = {"none", "none yet", "n/a", "task", "tasks", "todo", "-"}


class Outline(BaseModel):
    project_title: str = Field(max_length=120)
    deliverables: list[str] = Field(max_length=6, description="What will exist when the work is done")
    milestones: list[str] = Field(min_length=1, max_length=MAX_MILESTONES, description="Stages in the order they happen")
    risks: list[str] = Field(max_length=5, description="What could delay or endanger the work")


class ProposedTask(BaseModel):
    title: str = Field(max_length=150)
    description: str = Field(max_length=300)
    priority: Literal["high", "medium", "low"]
    minutes_low: int = Field(description="Shortest likely time in minutes")
    minutes_high: int = Field(description="Longest likely time in minutes")
    needs: list[str] = Field(max_length=3, description="Exact titles of earlier tasks that must be finished first")
    quote: str = Field(max_length=300, description="The sentence of the document that asks for this task, copied exactly, or empty")


class MilestoneTasks(BaseModel):
    tasks: list[ProposedTask] = Field(min_length=1, max_length=6)


class Step(BaseModel):
    title: str = Field(max_length=150)
    minutes: int


class Steps(BaseModel):
    steps: list[Step] = Field(min_length=2, max_length=8)


def _clean(text: str) -> str:
    return " ".join(text.split())


def _key(title: str) -> str:
    return _clean(title).casefold().strip(" .")


def _minutes(low: int, high: int) -> tuple[int, int, list[str]]:
    """Keep estimates within sense: at least five minutes, and the high one at most four times the low one."""
    warnings = [] if 0 < low <= high else ["AI gave no usable estimate; 30 to 60 minutes was proposed"]
    if warnings:
        low, high = 30, 60
    low = min(max(low, SMALLEST), LARGEST)
    return low, min(max(high, low), low * 4, LARGEST * 2), warnings


def complexity(minutes: int) -> int:
    return next(level for level, limit in ((1, 30), (2, 90), (3, 240), (4, 600), (5, 10**9)) if minutes <= limit)


def document_deadline(quote: str) -> date | None:
    found = deadlines_in(quote)
    return read_date(found[0]) if len(found) == 1 else None


def _source_text(job: BackgroundJob) -> tuple[str, str, list[str]]:
    """Return the title, the text without planted instructions, and warnings, for a document the owner owns."""
    payload, settings = job.payload, job_settings()
    with SessionLocal() as db:
        if payload.get("document_id"):
            row = db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.id == payload["document_id"], KnowledgeDocument.user_id == job.user_id))
            title, text = (row.title, row.extracted_text or "") if row else ("", "")
        else:
            row = db.scalar(select(ImportJob).where(ImportJob.id == payload["import_job_id"], ImportJob.user_id == job.user_id))
            title, text = (row.file.original_filename if row and row.file else "Work document", row.extracted_text or "") if row else ("", "")
    if not text.strip():
        raise jobs.JobError("This document has no text to plan from.")
    _, text, removed = clean_passages([], text)
    warnings = [f"{removed} sentence{'s were' if removed != 1 else ' was'} skipped because {'they speak' if removed != 1 else 'it speaks'} to an AI"] if removed else []
    room = settings.max_input_characters - 1500
    if len(text) > room:
        warnings.append(f"The document is long; only its first {room:,} characters were read")
        text = text[:room]
    return title, text, warnings


def _run_plan(job: BackgroundJob) -> dict[str, Any]:
    job_settings()
    payload = job.payload
    today, per_day = date.fromisoformat(payload["today"]), int(payload["minutes_per_day"])
    from_document = bool(payload.get("document_id") or payload.get("import_job_id"))
    warnings: list[str] = []
    if from_document:
        title, source, warnings = _source_text(job)
        brief = f"Document: {title}\n\n{source}"
        goal = "Turn the requirements, deliverables and deadlines of this document into a work plan."
    else:
        source, brief = "", f"Goal: {payload['objective']}"
        goal = "Make a work plan that reaches this goal."
    instructions = (
        "You are a careful project planner. You plan the work for one person. " + goal +
        " Use short, concrete titles that start with a verb. Do not invent dates."
    )
    try:
        outline = run_structured(job.user_id, "work_plan", instructions, brief, Outline, "Give the project title, deliverables, milestones in order, and risks.")
        milestones = list(dict.fromkeys(_clean(item) for item in outline.milestones if len(_clean(item)) > 1))[:MAX_MILESTONES]
        drafts: list[dict] = []
        titles: dict[str, int] = {}
        for number, milestone in enumerate(milestones):
            jobs.report_progress(job, number + 1, len(milestones) + 1)
            earlier = "\n".join(f"- {draft['title']}" for draft in drafts)
            reply = run_structured(
                job.user_id, "work_plan", instructions + (
                    " For each task copy the sentence of the document that asks for it into quote, or leave quote empty." if from_document else " Leave quote empty."
                ),
                brief, MilestoneTasks, "\n".join((
                    "Milestones of the plan, in order: " + "; ".join(f"{place}. {name}" for place, name in enumerate(milestones, start=1)) + ".",
                    f"Tasks already planned:\n{earlier}" if earlier else "No tasks are planned yet.",
                    f"Now list 2 to 6 concrete tasks for milestone {number + 1}: “{milestone}”.",
                    "title: a new task that starts with a verb, not the name of a milestone.",
                    "minutes_low and minutes_high: your estimate of the work in minutes, for example 60 and 120.",
                    "needs: titles of tasks already planned, or listed before in this reply, that must be finished first. Often empty.",
                )),
            )
            for proposed in reply.tasks:
                draft = _checked(proposed, milestone, titles, source, from_document)
                if draft and len(drafts) < MAX_TASKS:
                    titles[_key(draft["title"])] = len(drafts)
                    draft["position"] = len(drafts)
                    drafts.append(draft)
    except AIError as error:
        raise jobs.JobError(str(error)) from error
    if not drafts:
        raise jobs.JobError("Local AI did not propose any usable task. Try again with more detail.")
    if len(drafts) == MAX_TASKS:
        warnings.append(f"Plans stop at {MAX_TASKS} tasks. Add the rest yourself or plan them separately")
    warnings += _schedule(drafts, today, per_day, payload.get("target_date"))
    return {"plan_id": _save_plan(job, payload, outline, drafts, warnings, per_day), "tasks": len(drafts)}


def earlier_task(name: str, titles: dict[str, int]) -> int | None:
    """Find the earlier task that a name means: the same title, or one title of three words or more that begins the other, when only one fits.

    The model often names "Sketch the wireframes" as "Sketch the wireframes for each page".
    """
    wanted = _key(name)
    if wanted in titles:
        return titles[wanted]
    found = {place for title, place in titles.items() if min(len(title.split()), len(wanted.split())) >= 3 and (
        wanted.startswith(title + " ") or title.startswith(wanted + " ")
    )}
    return found.pop() if len(found) == 1 else None


def _checked(proposed: ProposedTask, milestone: str, titles: dict[str, int], source: str, from_document: bool) -> dict | None:
    title = _clean(proposed.title)
    if len(title) < 2 or _key(title) in titles or _key(title) in EMPTY_TITLES:
        return None
    low, high, warnings = _minutes(proposed.minutes_low, proposed.minutes_high)
    needs = []
    for name in proposed.needs:
        place = earlier_task(name, titles)
        if place is None:
            if _key(name):
                warnings.append(f"AI named a task that is not earlier in the plan: “{_clean(name)[:80]}”")
        elif place not in needs:
            needs.append(place)
    quote, due, due_source = _clean(proposed.quote), None, None
    if from_document:
        if quote and contains(quote, source):
            due = document_deadline(quote)
            due_source = "document" if due else None
        else:
            quote = ""
            warnings.append(NOT_IN_DOCUMENT)
    return {
        "title": title[:300], "description": _clean(proposed.description)[:2000] or None, "milestone": milestone[:200],
        "priority": PRIORITIES[proposed.priority], "complexity": complexity(high), "estimated_minutes_low": low, "estimated_minutes_high": high,
        "depends_on": needs, "source_quote": quote or None, "due_date": due, "due_date_source": due_source, "warnings": warnings,
    }


def _schedule(drafts: list[dict], today: date, per_day: int, target: str | None) -> list[str]:
    """Recommend dates: the plan is worked through in order, at the owner's minutes a day, from the next work day.

    A date written in the document stays, with a warning when the schedule ends later. A scheduled task never falls due
    before a task it needs.
    """
    ends = finish_days([draft["estimated_minutes_high"] for draft in drafts], next_work_day(date.fromordinal(today.toordinal() + 1)), per_day)
    for draft, end in zip(drafts, ends):
        if draft["due_date_source"] == "document":
            if end > draft["due_date"]:
                draft["warnings"].append(f"The schedule finishes this on {end.isoformat()}, after the date in the document")
        else:
            draft["due_date"], draft["due_date_source"] = end, "schedule"
    # A task cannot be finished before a task it needs. Tasks only need earlier ones, so one pass in order is enough.
    # The scored test found tasks put in December that needed a banner due on 5 February from the document.
    for draft in drafts:
        latest = max((drafts[place]["due_date"] for place in draft["depends_on"]), default=None)
        # The same day is fine: the schedule works through tasks in order within a day.
        if latest is None or draft["due_date"] >= latest:
            continue
        if draft["due_date_source"] == "document":
            draft["warnings"].append(f"The document gives {draft['due_date'].isoformat()}, before {latest.isoformat()}, when a task it needs is due")
        else:
            draft["due_date"] = next_work_day(date.fromordinal(latest.toordinal() + 1))
            draft["warnings"].append(f"Date moved after {latest.isoformat()}, when a task it needs is due")
    last = max(draft["due_date"] for draft in drafts) if drafts else today
    if target and last > date.fromisoformat(target):
        return [f"At {hours(per_day)} a work day the plan ends on {last.isoformat()}, after your target date {target}"]
    return []


def _save_plan(job: BackgroundJob, payload: dict, outline: Outline, drafts: list[dict], warnings: list[str], per_day: int) -> int:
    with SessionLocal() as db:
        jobs.hold(db, job)
        project = db.scalar(select(WorkProject).where(WorkProject.id == payload.get("project_id"), WorkProject.user_id == job.user_id)) if payload.get("project_id") else None
        deliverables = [_clean(item) for item in outline.deliverables if _clean(item)]
        plan = WorkPlanImport(
            user_id=job.user_id, project_id=project.id if project else None, import_job_id=None, status="awaiting_review",
            source="ai_document" if payload.get("document_id") or payload.get("import_job_id") else "ai_goal",
            objective=payload.get("objective"), proposed_project_title=(project.title if project else _clean(outline.project_title) or "AI work plan")[:200],
            extraction_method="local_ai_plan_v1", estimate_confidence="low",
            estimated_minutes_low=sum(draft["estimated_minutes_low"] for draft in drafts),
            estimated_minutes_high=sum(draft["estimated_minutes_high"] for draft in drafts),
            assumptions=[
                f"Dates are recommended by NEXUS: the tasks in order, at {hours(per_day)} a work day, Monday to Friday, using the high estimates.",
                "Estimates and dependencies come from AI. Treat them as a first guess and change them before you approve.",
                *(f"Deliverable: {item}" for item in deliverables),
            ],
            warnings=warnings, risks=[_clean(item) for item in outline.risks if _clean(item)],
        )
        db.add(plan)
        db.flush()
        db.add_all(WorkTaskDraft(user_id=job.user_id, plan_import_id=plan.id, confidence=Decimal("0.5"), source_location=None, **draft) for draft in drafts)
        db.commit()
        return plan.id


def _run_steps(job: BackgroundJob) -> dict[str, Any]:
    job_settings()
    with SessionLocal() as db:
        task = db.scalar(select(WorkTask).where(WorkTask.id == job.payload["task_id"], WorkTask.user_id == job.user_id))
        if task is None or task.status in {"completed", "cancelled"}:
            raise jobs.JobError("This task is no longer open.")
        about = "\n".join(filter(None, (
            f"Project: {task.project.title}", f"Task: {task.title}", task.description and f"Description: {task.description}",
            task.notes and f"Notes: {task.notes}", f"Estimate: {task.estimated_minutes_low} to {task.estimated_minutes_high} minutes",
        )))
        low, high, title, project_id = task.estimated_minutes_low, task.estimated_minutes_high, task.title, task.project_id
    try:
        reply = run_structured(
            job.user_id, "work_steps",
            "You split one task into small, concrete steps that one person does in order. Each step starts with a verb. Give each step its minutes.",
            about, Steps, "Which steps does this task need?",
        )
    except AIError as error:
        raise jobs.JobError(str(error)) from error
    steps, seen = [], set()
    for step in reply.steps:
        name = _clean(step.title)
        if len(name) > 1 and _key(name) not in seen:
            seen.add(_key(name))
            minutes = min(max(step.minutes, SMALLEST), 600)
            steps.append({"title": name[:300], "estimated_minutes_low": minutes, "estimated_minutes_high": minutes})
    if len(steps) < 2:
        raise jobs.JobError("Local AI did not propose usable steps. Try again.")
    total = sum(step["estimated_minutes_low"] for step in steps)
    warnings = [f"The steps add up to {hours(total)}, far from the task's estimate of {hours(low)} to {hours(high)}"] if not low / 2 <= total <= high * 2 else []
    with SessionLocal() as db:
        jobs.hold(db, job)
        plan = WorkPlanImport(
            user_id=job.user_id, project_id=project_id, parent_task_id=job.payload["task_id"], status="awaiting_review", source="ai_steps",
            proposed_project_title=f"Steps for: {title}"[:200], extraction_method="local_ai_steps_v1", estimate_confidence="low",
            estimated_minutes_low=total, estimated_minutes_high=total, warnings=warnings,
            assumptions=["The steps become subtasks of the task. Its own estimate then no longer counts; the steps count instead."],
        )
        db.add(plan)
        db.flush()
        db.add_all(WorkTaskDraft(
            user_id=job.user_id, plan_import_id=plan.id, position=place, priority=3, complexity=complexity(step["estimated_minutes_high"]),
            confidence=Decimal("0.5"), warnings=[], **step,
        ) for place, step in enumerate(steps))
        db.commit()
        return {"plan_id": plan.id, "tasks": len(steps)}


QUESTIONS = ("today", "at_risk", "blocked", "overdue", "week", "progress", "workload", "accuracy", "not_possible")
# Questions do not change tasks. The buttons do, after the owner looks.
_REQUEST = re.compile(
    r"^\W*(?:(?:please|kindly|can\s+you|could\s+you|will\s+you|nexus,?)\s+)*(?:create|add|make|delete|remove|mark|move|change|rename|assign|schedule|plan|break|split|set|update|close|finish|complete)\b"
    r"|(?<!\w)(?:बना\s*दो|हटा\s*दो|कर\s*दो|जोड़\s*दो|बदल\s*दो)(?!\w)", re.IGNORECASE,
)


# Words that leave no doubt about the kind of answer. Code corrects the model's choice with them, as in Money.
_CLEAR_KINDS = (
    ("at_risk", re.compile(r"\bat risk\b|\bgoing to (?:miss|be late)\b|\bwill (?:i )?miss\b|\brisky\b|देर\s+से\s+होंग|खतरे\s+में", re.IGNORECASE)),
    ("week", re.compile(r"\b(?:how (?:did|was) (?:my|the|this|last) week|weekly review|review (?:of )?(?:my|the|this|last) week)\b|(?:मेरा|पिछला|यह)\s+हफ़्ता\s+कैसा", re.IGNORECASE)),
    ("overdue", re.compile(r"\boverdue\b|\bpast (?:its|their|the) due date\b", re.IGNORECASE)),
)


def clear_kind(question: str, chosen: str) -> str:
    if chosen == "not_possible":
        return chosen
    found = [kind for kind, words in _CLEAR_KINDS if words.search(question)]
    return found[0] if len(found) == 1 else chosen


class WorkQuestion(BaseModel):
    question_type: Literal[QUESTIONS]
    project: str = Field(max_length=120, description="A project named in the question, or empty")


def _understand(job: BackgroundJob, question: str) -> WorkQuestion:
    return run_structured(
        job.user_id, "work_question",
        "You read a person's question about their own tasks and choose the one kind of answer it needs.\n"
        "today: what to work on today or next. at_risk: deadlines in danger, what will be late. blocked: what is blocking progress or waiting. "
        "overdue: tasks past their due date. week: how the last week went, what was finished. progress: how far a project is. "
        "workload: how much work is left, whether there is too much. accuracy: whether estimates were right, how long tasks really took. "
        "not_possible: requests to change tasks, and everything else.",
        question, WorkQuestion, "Which kind of answer does this need?",
    )


def answer_lines(db, user_id: int, kind: str, today: date, per_day: int, project: WorkProject | None) -> tuple[str, list[str]]:
    """Every line comes from code over the owner's own tasks."""
    statement = select(WorkTask).where(WorkTask.user_id == user_id)
    if project:
        statement = statement.where(WorkTask.project_id == project.id)
    tasks = list(db.scalars(statement.order_by(WorkTask.id)))
    work, scope = Workload(tasks, today, per_day), f" · {project.title}" if project else ""
    if kind == "today":
        chosen, used = work.today_plan()
        lines = [f"{item.task.title}: about {hours(item.minutes)} ({', '.join(item.reasons)})" for item in chosen]
        return f"Work for today{scope}", [*lines, f"Together about {hours(used)} of your {hours(per_day)}."] if lines else ["No open task is ready to start."]
    if kind in {"at_risk", "overdue"}:
        found = [item for item in work.risks() if kind == "at_risk" or item["kind"] == "overdue"]
        title = "Tasks at risk" if kind == "at_risk" else "Overdue tasks"
        return title + scope, [f"{item['title']}: {item['reason']}" for item in found] or ["None."]
    if kind == "blocked":
        return f"What holds work back{scope}", [
            f"{item['title']}: {item['reason']}" + (f" ({', '.join(item['waiting'][:3])})" if item["waiting"] else "") for item in work.blockers()
        ] or ["Nothing is blocked, and no task waits for another."]
    if kind == "week":
        week = work.week()
        lines = [f"Finished from {week['first_day'].isoformat()} to {week['last_day'].isoformat()}: {week['completed']} tasks."]
        if week["recorded_minutes"]:
            lines.append(f"Recorded time: {hours(week['recorded_minutes'])}, against estimates of {hours(week['estimated_minutes_of_timed'])} for the same tasks.")
        lines += [f"Overdue now: {week['overdue']}.", f"Due in the next 7 days: {week['due_next_7_days']} tasks, about {hours(week['minutes_due_next_7_days'])}."]
        return f"Your week{scope}", lines
    if kind == "progress":
        projects = [project] if project else list(db.scalars(select(WorkProject).where(WorkProject.user_id == user_id).order_by(WorkProject.id)))
        lines = []
        for item in projects:
            done = progress([task for task in tasks if task.project_id == item.id])
            lines.append(f"{item.title}: {done['completed']} of {done['tasks']} tasks done, {done['percent']}% of the estimated work")
        return "Project progress", lines or ["You have no projects yet."]
    if kind == "workload":
        load = work.load()
        return f"Workload{scope}", [
            f"Open work: about {hours(load['remaining_minutes'])} in {load['open_tasks']} tasks, {load['without_due_date']} without a due date.",
            f"Due within 7 days, overdue included: about {hours(load['due_this_week_minutes'])}; you have {hours(load['capacity_this_week_minutes'])} in that time.",
        ]
    if kind == "accuracy":
        factor = work.factor
        if factor is None:
            return "Estimates", ["Not enough history yet. This needs at least 5 finished tasks with recorded time."]
        return "Estimates", [f"Your finished tasks took {factor} times their middle estimate, taken as the middle of all of them. Risks and plans for today use this."]
    return "NEXUS cannot answer this from your tasks.", [
        "You can ask what to work on today, which tasks are at risk or overdue, what blocks progress, how your week went, how far a project is, "
        "how much work is left, and how good your estimates were. To plan, split or change tasks, use the buttons; NEXUS changes nothing from a question.",
    ]


def _run_question(job: BackgroundJob) -> dict[str, Any]:
    job_settings()
    question, today, per_day = str(job.payload["question"]), date.fromisoformat(job.payload["today"]), int(job.payload["minutes_per_day"])
    try:
        found = WorkQuestion(question_type="not_possible", project="") if _REQUEST.search(question) else _understand(job, question)
        found.question_type = clear_kind(question, found.question_type)
    except AIError as error:
        raise jobs.JobError(str(error)) from error
    with SessionLocal() as db:
        project = None
        name = _clean(found.project)
        # A project counts only when the question names it and it is the owner's.
        if len(name) > 1 and contains(name, question):
            matches = [item for item in db.scalars(select(WorkProject).where(WorkProject.user_id == job.user_id)) if contains(name, item.title) or contains(item.title, question)]
            project = matches[0] if len(matches) == 1 else None
        title, lines = answer_lines(db, job.user_id, found.question_type, today, per_day, project)
    return {"answered": found.question_type != "not_possible", "title": title, "lines": lines}


jobs.HANDLERS["work_plan"] = jobs.JobHandler("ai", _run_plan)
jobs.HANDLERS["work_steps"] = jobs.JobHandler("ai", _run_steps)
jobs.HANDLERS["work_question"] = jobs.JobHandler("ai", _run_question)
