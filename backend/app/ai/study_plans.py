"""Suggests the topics of a study plan with local AI. Code makes the calendar, and nothing is saved until the learner accepts."""

import json
import re
from collections import Counter
from typing import Any

from pydantic import BaseModel, Field, create_model
from sqlalchemy import select

from ..database import SessionLocal
from ..models import BackgroundJob, LearningGoal, LearningTopic
from ..services import jobs
from ..services.passages import find_documents
from .gateway import run_structured
from .provider import AIError
from .reading import PART_FAILURES, foreign, job_settings, mostly_hindi, stems
from .tutor import GENERAL_LABEL


MAX_SUGGESTED = 15
# Words that appear in many titles and do not name a subject.
COMMON_TITLE_WORDS = {"introd", "basics", "basic", "advanc", "learn", "using", "with", "and", "the", "for", "what", "how", "into"}


class PlanTopic(BaseModel):
    name: str = Field(max_length=80, description="The topic in one to six words")
    what_to_learn: str = Field(max_length=160, description="One short sentence")


class HindiTitle(BaseModel):
    number: int = Field(description="The number of the title")
    title_in_hindi: str = Field(max_length=80, description="The same title in two to six Hindi words")


def _in_hindi(user_id: int, titles: list[str]) -> dict[str, str]:
    """Return Hindi titles for English ones. A title without a usable translation is left out."""
    schema = create_model("HindiTitles", titles=(list[HindiTitle], Field(min_length=len(titles), max_length=len(titles))))
    try:
        reply = run_structured(
            user_id, "study_plan",
            "You translate titles of study topics into simple everyday Hindi, as a teacher in India says them. Keep the meaning and add nothing. "
            "Write technical words that Indians use in English in Devanagari letters, and write \"and\" as \"और\".",
            "\n".join(f"{number}. {title}" for number, title in enumerate(titles, start=1)), schema, "Translate every title.",
        )
    except AIError as error:
        if error.code in PART_FAILURES:
            return {}
        raise jobs.JobError(str(error)) from error
    found: dict[str, str] = {}
    for item in reply.titles:
        title = " ".join(item.title_in_hindi.split())
        # Two different topics may not get the same name, and a title that was cut off says little.
        usable = mostly_hindi(title) and len(title) < 79 and not _loops(title) and not foreign(title) and title not in found.values()
        if 1 <= item.number <= len(titles) and usable:
            found[titles[item.number - 1]] = title
    return found


def _loops(text: str) -> bool:
    """Report a phrase that comes back again and again. A small model can get stuck, most often in Hindi."""
    words = re.findall(r"[^\s,.;:()।]+", text.lower())
    pairs = Counter(zip(words, words[1:]))
    return any(count >= 3 for count in pairs.values()) or any(count >= 2 for count in pairs.values()) and len(words) < 10


def _key(title: str) -> str:
    return " ".join(title.lower().split()).strip(" .")


def _material(db, user_id: int, title: str) -> dict[str, Any] | None:
    """Return the learner's own document that speaks about every subject word of a topic."""
    words = {word for word in stems(title) if len(word) > 2 and word not in COMMON_TITLE_WORDS}
    for passage in find_documents(db, user_id, title, 3) if words else []:
        if words <= stems(f"{passage.title} {passage.text}"):
            return {"id": passage.document_id, "title": passage.title}
    return None


# The list of own topics shows their status, and the model may copy it into a name.
_STATUS = re.compile(r"\s*\((?:not started|in progress|mastered)\)$", re.IGNORECASE)


def _run_plan(job: BackgroundJob) -> dict[str, Any]:
    settings = job_settings()
    request, days = str(job.payload["request"]), int(job.payload["days"])
    with SessionLocal() as db:
        goal = db.scalar(select(LearningGoal).where(LearningGoal.id == int(job.payload["goal_id"]), LearningGoal.user_id == job.user_id))
        if goal is None:
            raise jobs.JobError("This learning goal was deleted.")
        existing = db.execute(select(LearningTopic.id, LearningTopic.title, LearningTopic.status, LearningTopic.description).where(
            LearningTopic.goal_id == goal.id, LearningTopic.user_id == job.user_id,
        ).order_by(LearningTopic.id)).all()
        content = f"Goal: {goal.title}\n{(goal.description or '')[:600]}"
    if existing:
        content += "\nTopics the learner already has:\n" + "\n".join(f"- {row.title} ({row.status.replace('_', ' ')})" for row in existing)
    hindi = mostly_hindi(request)
    wanted = max(3, min(MAX_SUGGESTED, days // 3 + 2))
    # Without a minimum the model once stopped after a single topic.
    schema = create_model("PlanTopics", topics=(list[PlanTopic], Field(min_length=max(2, wanted // 2), max_length=MAX_SUGGESTED)))
    try:
        reply = run_structured(
            job.user_id, "study_plan",
            "You plan what a learner studies. List topics in the order they should be learned, so that each one builds on those before it. "
            "Stay inside the subject the learner asks for. Keep topics the learner already has and reuse their exact names. "
            "Every topic is different, like the chapters of a school book. Do not give dates, hours or links.",
            content[:settings.max_input_characters], schema,
            f"The learner wrote: {json.dumps(request, ensure_ascii=False)}. The plan lasts {days} days. List about {wanted} topics."
            # Asked for Hindi, the small model wrote words without meaning, or a reply that was cut off.
            + (" Write in English, also when the learner wrote in Hindi." if hindi else ""),
        )
    except AIError as error:
        raise jobs.JobError(str(error)) from error

    # The model once listed the learner's own sentence as a topic. A short request such as "Python" is a fair name.
    suggested = [item for item in reply.topics if len(request.split()) < 4 or _key(request) not in _key(item.name)]
    known = {_key(row.title): row for row in existing}
    new = [title for item in suggested if _key(title := _STATUS.sub("", " ".join(item.name.split()))) not in known]
    translated = _in_hindi(job.user_id, new) if hindi and new else {}
    topics: list[dict[str, Any]] = []
    seen: set[str] = set()
    with SessionLocal() as db:
        for item in suggested:
            title = _STATUS.sub("", " ".join(item.name.split()))
            key = _key(title)
            if len(title) < 2 or key in seen or _loops(title) or foreign(title, request):
                continue
            about = " ".join(item.what_to_learn.split())
            about = "" if _loops(about) or foreign(about, request) else about
            seen.add(key)
            row = known.get(key)
            shown = translated.get(title, title)
            if shown != title:
                # The English words stay readable, because a translation can be wrong.
                about = f"{title}. {about}".strip()
            topics.append({
                "topic_id": row.id if row else None, "title": row.title if row else shown,
                "description": (row.description if row else None) or about or None,
                "document": None if row else _material(db, job.user_id, shown),
            })
    if len(topics) < (2 if days >= 7 else 1):
        raise jobs.JobError("Local AI could not suggest topics. Describe what you want to learn in other words, or add topics yourself.")
    # The learner's own unfinished topics are never dropped by the model.
    topics += [
        {"topic_id": row.id, "title": row.title, "description": row.description, "document": None}
        for row in existing if row.status != "mastered" and _key(row.title) not in seen
    ]
    return {"topics": topics, "label": GENERAL_LABEL}


jobs.HANDLERS["study_plan"] = jobs.JobHandler("ai", _run_plan)
