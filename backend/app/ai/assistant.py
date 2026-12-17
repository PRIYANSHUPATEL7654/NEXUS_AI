"""The conversational assistant: understands a message in its conversation and lets the right part of NEXUS answer it.

The model only chooses which part answers and rewrites a follow-up into a complete question. Documents answer with
checked quotes, Money and Work with lists made by code, Learn and the daily brief from code alone. Only a general question
that is not about the person's records gets an answer written by the model, and it is labelled as such.
The assistant changes no record. It may suggest a memory entry, which the owner accepts or deletes.
"""

import re
from datetime import date, datetime, timezone
from types import SimpleNamespace
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..database import SessionLocal
from ..models import BackgroundJob, Conversation, ConversationMessage, KnowledgeDocument, LearningTopic, MemoryEntry, User, WorkTask
from ..services import jobs
from ..services.intelligence import daily_brief, learning_progress
from ..services.quiz_results import topic_results
from ..services.user_time import user_today
from ..services.work_insights import Workload, hours
from . import documents, money_questions, work_plans
from .gateway import run_structured
from .provider import AIError
from .reading import job_settings


AREAS = ("documents", "money", "work", "learn", "brief", "general", "not_possible")
HISTORY_MESSAGES = 6
MAX_MEMORY = 50
FULL = f"Memory holds at most {MAX_MEMORY} entries. Delete one under Memory first."
HISTORY_CHARACTERS = 400
PRIVATE = "This looks like private details, such as a number, an email address or a password, so NEXUS does not keep it."
GENERAL_LABEL = "General answer from local AI, not from your records. It can be wrong."
NOT_POSSIBLE = (
    "I can answer from your documents, money records, tasks and learning progress, give a daily brief, and answer general questions. "
    "I cannot change, send or delete anything from a conversation yet."
)

# Things that should not be kept in memory: secrets, identity numbers, long numbers and addresses for mail.
SENSITIVE = re.compile(
    r"\b(?:passwords?|passcodes?|pins?|otps?|cvv|aadhaar|aadhar|pan\s*(?:card|number|no)|ssn|social security|"
    r"account\s*(?:number|no)|card\s*(?:number|no)|ifsc|upi\s*pin|api\s*keys?|tokens?|secrets?)\b"
    r"|\d[\d\s-]{5,}\d|[\w.+-]+@[\w-]+\.[\w.]+|पासवर्ड|पिन\b", re.IGNORECASE,
)
_REMEMBER = re.compile(
    r"^\W*(?:(?:please|kindly|nexus,?|and)\s+)*(?:remember|keep in mind|note|don'?t forget)(?:\s+(?:that|this))?\s*[:,-]?\s*(?P<fact>.+)$"
    r"|^(?P<hindi>.+?)\s*(?:यह\s+)?याद\s+रख(?:ना|ो|ें|िए)", re.IGNORECASE,
)
# Requests to act. The assistant has no tools that write until Phase 8.
_REQUEST = re.compile(
    r"^\W*(?:(?:please|kindly|can\s+you|could\s+you|will\s+you|nexus,?)\s+)*(?:create|add|make|delete|remove|mark|move|change|rename|send|pay|transfer|book|"
    r"schedule|cancel|update|set|close|finish|complete|email|buy)\b|(?<!\w)(?:बना\s*दो|हटा\s*दो|भेज\s*दो|कर\s*दो|जोड़\s*दो|बदल\s*दो)(?!\w)",
    re.IGNORECASE,
)


class Understood(BaseModel):
    area: Literal[AREAS]
    question: str = Field(max_length=400, description="The message as one complete question, with what the earlier turns refer to")


class GeneralAnswer(BaseModel):
    answer: str = Field(max_length=1200)


def is_sensitive(text: str) -> bool:
    return bool(SENSITIVE.search(text))


def memory_request(message: str) -> str | None:
    """Return what the person asked to remember, in their own words, or None."""
    found = _REMEMBER.match(" ".join(message.split()))
    if not found:
        return None
    fact = (found["fact"] or found["hindi"] or "").strip(" .")
    return fact[:1].upper() + fact[1:] if len(fact) > 2 else None


def _history(messages: list[ConversationMessage]) -> str:
    lines = []
    for item in messages[-HISTORY_MESSAGES:]:
        lines.append(f"{'Person' if item.role == 'user' else 'NEXUS'}: {item.content[:HISTORY_CHARACTERS]}")
    return "\n".join(lines)


def _understand(job, message: str, history: str, memory: list[str], previous: str | None) -> Understood:
    remembered = "\n".join(f"- {item}" for item in memory) or "- nothing"
    # In the trial the model copied every follow-up unchanged when the rewrite was only described in the instructions.
    # With the two questions side by side and an example on other words, it has something concrete to combine.
    question = message if previous is None else (
        f"Previous question: {previous}\nNew message: {message}\n"
        "If the new message continues the previous question, write it as one complete question that keeps what it continues. "
        "For example, after 'How many hours did I sleep in March?' the message 'and April?' becomes 'How many hours did I sleep in April?'. "
        "Otherwise copy the new message."
    )
    return run_structured(
        job.user_id, "assistant",
        "You route a person's message in NEXUS, their private workspace, to the part that can answer it.\n"
        "documents: what their saved documents, notes or files say. money: their spending, income, budgets, savings goals, transactions. "
        "work: their tasks, projects, deadlines, what to work on, what is blocked. learn: their learning goals, topics, weak areas, quizzes, revision. "
        "brief: an overview of their day across everything. general: a general question that is not about their own records, such as an explanation of a concept. "
        "not_possible: requests to change, create, send or delete something, and anything else.\n"
        "Give the message as one complete question in the person's language. Do not answer it.",
        f"Earlier turns:\n{history or '(none)'}\n\nThings the person asked NEXUS to keep in mind:\n{remembered}",
        Understood, question,
    )


_DOCUMENT_WORDS = re.compile(r"\b(?:documents?|pdfs?|files?|notes?|contracts?|agreements?|lease|policy|policies)\b|दस्तावेज़|फ़ाइल", re.IGNORECASE)
_CONCEPT = re.compile(r"^\W*(?:please\s+)?(?:explain|define|describe|what\s+(?:is|are|does)|how\s+(?:does|do)|why\s+(?:does|do|is)|give\s+(?:me\s+)?an?\s+examples?|tell\s+me\s+about)\b", re.IGNORECASE)
_PERSONAL = re.compile(r"\b(?:my|mine|me|i|i'm|i've|our)\b|मेरा|मेरी|मेरे|मैंने|मुझे", re.IGNORECASE)
_CONTINUES = re.compile(r"^\W*(?:and|what\s+about|how\s+about|also|aur)\b|^\W*और", re.IGNORECASE)
_POINTS_BACK = re.compile(r"\b(?:that|it|this|those|these|there)\b|उसका|उसकी|उसके", re.IGNORECASE)
_BRIEF = re.compile(r"\b(?:daily\s+brief|brief\s+me|my\s+day|plan\s+for\s+today)\b", re.IGNORECASE)
_SKIP = {"the", "and", "for", "with", "from", "notes", "document", "file", "agreement", "brief"}


def title_words(titles: list[str]) -> set[str]:
    return {word for title in titles for word in re.findall(r"\w{4,}", title.lower()) if word not in _SKIP}


def corrected_area(message: str, area: str, previous: str | None, titles: set[str]) -> str:
    """Correct the model's choice where the words leave no doubt. In the trial the model sent "my lease" to a general
    answer and "Explain recursion" to Learn, because a topic had that name."""
    personal, named = bool(_PERSONAL.search(message)), bool(set(re.findall(r"\w{4,}", message.lower())) & titles)
    about_documents = named or bool(_DOCUMENT_WORDS.search(message))
    if _CONCEPT.search(message) and not personal and not about_documents:
        return "general"
    if area not in {"documents", "not_possible"} and about_documents and (personal or named):
        return "documents"
    if _BRIEF.search(message):
        return "brief"
    records = {"documents", "money", "work", "learn"}
    # "how much is the deposit for that?" after a document answer is about the document, whatever its words suggest.
    if previous in records and area != "not_possible" and _POINTS_BACK.search(message):
        return previous
    if previous in records and area == "general" and _CONTINUES.search(message):
        return previous
    return area


def follows_on(message: str) -> bool:
    return bool(_CONTINUES.search(message) or _POINTS_BACK.search(message)) or len(message.split()) <= 3


def kept_question(message: str, rewritten: str, previous: str | None, area: str) -> str:
    """Choose between the message and the model's rewrite. In the trial the model often joined the previous question and the
    new one. Money and Documents read the words, so "food this month and last month" still finds last month's food.
    Work, Learn and general answers then answered the previous question again, so for them the message is kept as written."""
    if previous is None or not rewritten.strip():
        return message
    if " ".join(rewritten.lower().split()).startswith(" ".join(previous.lower().rstrip(" ?.!।").split())):
        return rewritten if follows_on(message) and area in {"money", "documents"} else message
    return rewritten


def _part(job: BackgroundJob, payload: dict[str, Any]) -> SimpleNamespace:
    """The same running job, with the payload that one part of NEXUS expects."""
    return SimpleNamespace(id=job.id, lease_token=job.lease_token, user_id=job.user_id, kind=job.kind, payload=payload)


def _learn(db, user: User) -> dict[str, Any]:
    progress = learning_progress(db, user.id, 10)
    topics = list(db.scalars(select(LearningTopic).where(LearningTopic.user_id == user.id).order_by(LearningTopic.id)))
    results = topic_results(db, user.id, topics)
    weak = [item for item in results if item["standing"] == "weak"]
    lines = [f"Active goals: {', '.join(goal['title'] for goal in progress['goals']) or 'none'}."]
    lines += [f"Weak: {item['topic_title']}, {item['recent_percent']:g}% right recently in {item['answered']} answers." for item in weak[:5]]
    gaps = [item for item in progress["topics"] if item["skill_gap"] > 0][:5]
    lines += [f"{item['title']}: level {item['current_level']} of {item['target_level']}." for item in gaps]
    if not weak and not gaps:
        lines.append("No topic is weak or below its target level.")
    return {"answered": bool(progress["goals"] or topics), "title": "Your learning", "lines": lines}


def _brief(db, user: User, today: date) -> dict[str, Any]:
    brief = daily_brief(db, user)
    tasks = list(db.scalars(select(WorkTask).where(WorkTask.user_id == user.id)))
    chosen, used = Workload(tasks, today, 240).today_plan()
    lines = [brief["summary"], *(f"{section['title']}: {section['value']}. {section['detail']}." for section in brief["sections"])]
    if chosen:
        lines.append("Work for today: " + "; ".join(f"{item.task.title} ({hours(item.minutes)})" for item in chosen) + f", about {hours(used)} in all.")
    return {"answered": True, "title": brief["greeting"], "lines": lines}


def text_of(result: dict[str, Any]) -> str:
    """A plain-text form of an answer, kept in the conversation so that follow-ups can refer to it."""
    if result.get("points") is not None and "lines" not in result:
        body = [point["statement"] for point in result["points"]] or [result.get("message") or ""]
    else:
        body = [*result.get("explanation", []), *result.get("lines", [])]
    title = result.get("title")
    return "\n".join(filter(None, [title, *body]))[:4000]


def _run(job: BackgroundJob) -> dict[str, Any]:
    job_settings()
    conversation_id, message = int(job.payload["conversation_id"]), str(job.payload["message"])
    with SessionLocal() as db:
        conversation = db.scalar(select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == job.user_id))
        if conversation is None:
            raise jobs.JobError("This conversation no longer exists.")
        earlier = [item for item in conversation.messages if item.id < int(job.payload["message_id"])]
        memory = list(db.scalars(select(MemoryEntry.text).where(MemoryEntry.user_id == job.user_id, MemoryEntry.status == "active").order_by(MemoryEntry.id)))
        titles = title_words(list(db.scalars(select(KnowledgeDocument.title).where(KnowledgeDocument.user_id == job.user_id))))
        user = db.get(User, job.user_id)
        today, currency = user_today(user), user.profile.preferred_currency if user.profile else "INR"
    remember = memory_request(message)
    try:
        if remember is not None:
            understood = Understood(area="general", question=message)
        elif _REQUEST.search(message):
            understood = Understood(area="not_possible", question=message)
        else:
            asked = [item.content for item in earlier if item.role == "user"]
            answered = [item.details.get("area") for item in earlier if item.role == "assistant"]
            understood = _understand(job, message, _history(earlier), memory, asked[-1] if asked else None)
            understood.area = corrected_area(message, understood.area, answered[-1] if answered else None, titles)
            understood.question = kept_question(message, understood.question, asked[-1] if asked else None, understood.area)
        jobs.report_progress(job, 1, 2)
        result = _answer(job, understood, today, currency, memory, remember)
    except AIError as error:
        raise jobs.JobError(str(error)) from error
    with SessionLocal() as db:
        jobs.hold(db, job)
        conversation = db.get(Conversation, conversation_id)
        if conversation is None:
            raise jobs.JobError("This conversation no longer exists.")
        details = {"area": understood.area, "understood": understood.question}
        if remember is not None:
            kept = _remember(db, job.user_id, conversation_id, remember)
            details.update(area="memory", memory=kept)
            if not kept["saved"]:
                result = {"answered": False, "title": "", "lines": [kept["reason"]]}
        details["result"] = result
        answer = ConversationMessage(
            conversation_id=conversation_id, user_id=job.user_id, role="assistant", content=text_of(result) or NOT_POSSIBLE, details=details,
        )
        db.add(answer)
        conversation.updated_at = datetime.now(timezone.utc)
        db.commit()
        return {"message_id": answer.id, "area": understood.area}


def _answer(job, understood: Understood, today: date, currency: str, memory: list[str], remember: str | None) -> dict[str, Any]:
    question = understood.question
    if remember is not None:
        return {"answered": True, "title": "", "lines": [f"Noted: “{remember[:300]}”. You can change or delete it under Memory."]}
    if understood.area == "documents":
        return documents._run_question(_part(job, {"question": question}))
    if understood.area == "money":
        return money_questions._run(_part(job, {"question": question, "currency": currency, "today": today.isoformat()}))
    if understood.area == "work":
        return work_plans._run_question(_part(job, {"question": question, "today": today.isoformat(), "minutes_per_day": 240}))
    if understood.area in {"learn", "brief"}:
        with SessionLocal() as db:
            user = db.get(User, job.user_id)
            return _learn(db, user) if understood.area == "learn" else _brief(db, user, today)
    if understood.area == "general":
        remembered = "\n".join(f"- {item}" for item in memory) or "- nothing"
        reply = run_structured(
            job.user_id, "assistant",
            "Answer a general question briefly and plainly, in the person's language. You cannot see the person's records: "
            "never state facts about their documents, money, tasks or learning. If the question needs them, say which part of NEXUS to ask.",
            f"Things the person asked NEXUS to keep in mind:\n{remembered}", GeneralAnswer, question,
        )
        return {"answered": True, "title": "", "lines": [" ".join(reply.answer.split())], "label": GENERAL_LABEL}
    return {"answered": False, "title": "", "lines": [NOT_POSSIBLE]}


def _remember(db, user_id: int, conversation_id: int, fact: str) -> dict[str, Any]:
    """Keep what the person asked to remember, in their own words. Private details are refused."""
    if is_sensitive(fact):
        return {"saved": False, "reason": PRIVATE}
    if db.scalar(select(func.count(MemoryEntry.id)).where(MemoryEntry.user_id == user_id)) >= MAX_MEMORY:
        return {"saved": False, "reason": FULL}
    entry = MemoryEntry(user_id=user_id, text=fact[:300], status="active", source="user", conversation_id=conversation_id)
    db.add(entry)
    db.flush()
    return {"saved": True, "entry_id": entry.id, "text": entry.text}


jobs.HANDLERS["assistant_message"] = jobs.JobHandler("ai", _run)
