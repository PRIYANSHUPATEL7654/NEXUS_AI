"""Teaches one topic with local AI.

A reply keeps two things apart. Points come from the learner's documents, each with
the sentence that supports it. Everything else is the model's own words, always saved
with a label that says nobody checked it.
"""

import json
import re
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import SessionLocal
from ..models import BackgroundJob, KnowledgeDocument, LearningTopic, QuizAttempt, QuizQuestion, TutorMessage
from ..services import jobs
from ..services.passages import FoundPassage, document_passages, find_passages
from ..services.quiz_generation import says_the_same
from .config import AISettings
from .documents import PASSAGES_PER_ANSWER, fitting, question_vector
from .gateway import run_structured
from .planted import clean_passages
from .provider import AIError
from .reading import FACT_LIMIT, PART_FAILURES, Fact, ask_part, foreign, job_settings, mostly_hindi, split_sentences, with_source


GENERAL_LABEL = "General knowledge, not checked"
NOT_IN_DOCUMENTS = "Your documents do not answer this."
REMEMBERED_MESSAGES = 6
REMEMBERED_CHARACTERS = 400
MOST_FACTS = 6
# An example or an exercise is the reply. A few facts are enough beside it.
FEW_FACTS = 3
# What a button asks for: the words shown to the learner, and the task for the model.
ACTIONS = {
    "explain_simple": ("Explain this in simple words.", "Explain the topic in simple words for someone who is new to it. Use short sentences and at most 100 words."),
    "explain_technical": ("Explain this in technical detail.", "Explain the topic precisely with the right technical terms, and say what each term means. Use at most 180 words."),
    "example": ("Give me a practical example.", "Give one practical example: a person who meets or uses the topic itself, as it is in the listed facts. Do not compare the topic with something else, and do not move its rules to another place. Use at most 80 words."),
    "exercise": ("Give me an exercise.", "Write one exercise that practises the topic, and a short sample answer."),
    "explain_mistake": ("Explain my wrong answer.", "Explain in two or three short sentences why the right answer is right and what the learner mixed up. Use only what the document says, and do not invent other reasons."),
    "ask": ("", "Answer the learner's question in at most 100 words."),
}
# Only the learner's own papers can answer these. A guess would look like a fact about their life.
ABOUT_OWN_PAPERS = re.compile(
    r"\b(?:my|mine|our|ours)\b|\b(?:this|the|that)\s+(?:document|file|notes?|page|letter|lease|contract|policy|report|bill|invoice)\b"
    r"|मेर[ाीे]|हमार[ाीे]|दस्तावेज़|दस्तावेज",
    re.IGNORECASE,
)


# "Why?" and "say that in other words" ask about the reply before them.
REFERS_BACK = re.compile(
    r"^\W*(?:why|how|how so|how come|more|go on|explain)\W*$|\b(?:that|this|it|these|those|again|other words|simpler|more about)\b|इसे|इसका|यह|फिर से|दूसरे शब्दों|^\W*क्यों\W*$",
    re.IGNORECASE,
)


WEEKDAYS = {
    name: day for day, names in enumerate((
        ("monday", "सोमवार"), ("tuesday", "मंगलवार"), ("wednesday", "बुधवार"), ("thursday", "गुरुवार", "बृहस्पतिवार"),
        ("friday", "शुक्रवार"), ("saturday", "शनिवार"), ("sunday", "रविवार"),
    )) for name in names
}


class TutorFacts(BaseModel):
    # Ollama writes fields in alphabetical order. A small model that must judge first often says no too early.
    facts: list[Fact] = Field(max_length=5)
    passages_answer_it: bool = Field(description="False when the passages say nothing about it")


class Explanation(BaseModel):
    # With this field after the text, the model filled the text with remarks about itself.
    can_answer: bool = Field(description=(
        "True for anything you know well, also outside the topic. False when you would have to guess, when only the learner's "
        "private papers can answer, or when it is about a person, place or group that is not widely known"
    ))
    text: str = Field(max_length=1600)


class HindiExplanation(Explanation):
    # Hindi needs about three times as many tokens for each letter, and a reply that is cut off is lost.
    text: str = Field(max_length=600)


class Exercise(BaseModel):
    exercise: str = Field(max_length=700)
    sample_answer: str = Field(max_length=700)


class HindiExercise(Exercise):
    exercise: str = Field(max_length=300)
    sample_answer: str = Field(max_length=300)


def _level(topic: LearningTopic) -> str:
    return "beginner" if topic.current_level < 35 else "intermediate" if topic.current_level < 70 else "advanced"


def _passages(job: BackgroundJob, topic: LearningTopic, query: str, settings: AISettings) -> tuple[list[FoundPassage], dict[int, str], int]:
    """Return passages for the reply without text written for an AI, the text of their documents, and the number of cut sentences."""
    vector, model = question_vector(job.user_id, query)
    with SessionLocal() as db:
        found = find_passages(db, job.user_id, query, PASSAGES_PER_ANSWER, vector, model, topic.source_document_id)
        if not found and topic.source_document_id:
            found = document_passages(db, job.user_id, topic.source_document_id)[:PASSAGES_PER_ANSWER]
        texts = dict(db.execute(select(KnowledgeDocument.id, KnowledgeDocument.extracted_text).where(
            KnowledgeDocument.user_id == job.user_id, KnowledgeDocument.id.in_({item.document_id for item in found}),
        )).tuples().all())
    cleaned: list[FoundPassage] = []
    skipped = 0
    for item in found:
        kept, _, _ = clean_passages([item], texts[item.document_id])
        cleaned += kept
    for document_id, text in list(texts.items()):
        _, texts[document_id], cut = clean_passages([], text)
        skipped += cut
    return fitting(cleaned, settings), texts, skipped


def _facts(job: BackgroundJob, passages: list[FoundPassage], texts: dict[int, str], topic: str, question: str) -> list[dict[str, Any]]:
    """Return statements from the documents, each with the sentence that supports it."""
    task = f"Answer this question of a learner: {json.dumps(question, ensure_ascii=False)}" if question else (
        f"List up to 5 facts that a learner of this topic should know first: {json.dumps(topic, ensure_ascii=False)}"
    )
    reply = ask_part(
        job, "tutor",
        "Pick facts from the numbered passages. Use only the passages. Each item holds one fact in one short sentence that keeps the words of "
        "the passage, with the number of its passage. If the passages say nothing about it, leave facts empty.",
        passages, TutorFacts, task,
    )
    if reply is None or (question and not reply.passages_answer_it):
        return []
    points: list[dict[str, Any]] = []
    for fact in _one_by_one(reply.facts):
        # Names may appear anywhere in the same document, but never in another one.
        point = next(filter(None, (with_source(fact, [item], texts[item.document_id]) for item in passages)), None)
        if point and says_the_same(point["statement"], point["quote"]) and point["statement"] not in [item["statement"] for item in points]:
            points.append(point)
    return points


def _one_by_one(facts: list[Fact]) -> list[Fact]:
    """Split facts that are whole paragraphs, and leave out a last sentence that was cut off."""
    single = []
    for fact in facts:
        sentences = split_sentences(fact.statement)
        if len(sentences) > 1 and len(fact.statement) >= FACT_LIMIT - 5 and not fact.statement.rstrip().endswith((".", "!", "?", "।")):
            sentences.pop()
        # Two words are a heading, not a fact.
        single += [fact.model_copy(update={"statement": sentence}) for sentence in sentences if len(sentence.split()) > 2]
    return single


def _whole(text: str, limit: int, source: str) -> str:
    """Return a reply without a last sentence that was cut off, and without sentences that slipped into another alphabet."""
    text = text.strip()
    cut = len(text) >= limit - 5
    if not cut and not foreign(text, source):
        return text
    pieces = re.findall(r".+?(?:[.!?।](?=\s|$)\s*|\n+|$)", text, re.DOTALL)
    if cut and len(pieces) > 1 and not pieces[-1].rstrip().endswith((".", "!", "?", "।")):
        pieces.pop()
    return "".join(piece for piece in pieces if not foreign(piece, source)).strip()


def _days(text: str) -> set[int]:
    return {day for name, day in WEEKDAYS.items() if name in text.lower()}


def _without_other_days(text: str, facts: str) -> str:
    """Leave out sentences that join a day of the documents with another one.

    From "the train does not run on Monday" the local model made "it does not run on Saturday and Monday".
    """
    known = _days(facts)
    pieces = re.findall(r".+?(?:[.!?।](?=\s|$)\s*|\n+|$)", text, re.DOTALL)
    return "".join(piece for piece in pieces if not (_days(piece) & known and _days(piece) - known)).strip()


def _own_words(job: BackgroundJob, content: str, task: str, hindi: bool, exercise: bool) -> BaseModel | None:
    """Return the model's own explanation, or nothing when only this reply failed."""
    schema = (HindiExercise if hindi else Exercise) if exercise else (HindiExplanation if hindi else Explanation)
    try:
        return run_structured(
            job.user_id, "tutor",
            "You are a patient tutor. Fit your words to the learner's level. Say only what you are sure of. "
            "Never change a listed fact, add a condition to it or contradict it. Leave out exact dates, records and names of places that you are not sure of. "
            "Never state facts about the learner's private life or papers unless they are listed in the material.",
            content, schema, task + (" Write in Hindi." if hindi else ""),
        )
    except AIError as error:
        if error.code in PART_FAILURES:
            return None
        raise jobs.JobError(str(error)) from error


def _remembered(db: Session, job: BackgroundJob, topic: LearningTopic) -> list[TutorMessage]:
    latest = db.scalars(select(TutorMessage).where(
        TutorMessage.topic_id == topic.id, TutorMessage.user_id == job.user_id,
    ).order_by(TutorMessage.id.desc()).limit(REMEMBERED_MESSAGES)).all()
    return list(reversed(latest))


def _mistake(db: Session, job: BackgroundJob, question_id: int) -> tuple[str, str, dict[str, Any] | None]:
    """Return the question, what the model may read about the wrong answer, and the source of the right one."""
    question = db.scalar(select(QuizQuestion).where(
        QuizQuestion.id == question_id, QuizQuestion.user_id == job.user_id, QuizQuestion.topic_id == int(job.payload["topic_id"]),
    ))
    attempt = question and db.scalar(select(QuizAttempt).where(
        QuizAttempt.question_id == question.id, QuizAttempt.user_id == job.user_id,
    ).order_by(QuizAttempt.id.desc()).limit(1))
    if question is None or attempt is None:
        raise jobs.JobError("This question or its answer was deleted.")
    right = question.answer_text or question.options[question.correct_option_index]
    given = attempt.answer_text or question.options[attempt.selected_option_index]
    content = f"Question: {question.question}\nRight answer: {right}\nThe learner's answer: {given}\n" + (
        f"The document says: {question.quote}" if question.quote else ""
    )
    if not question.quote or not question.source_document_id:
        return question.question, content, None
    title = db.scalar(select(KnowledgeDocument.title).where(KnowledgeDocument.id == question.source_document_id))
    return question.question, content, {
        "statement": f"The right answer is: {right}", "quote": question.quote, "document_id": question.source_document_id,
        "title": title or "", "page_number": question.page_number, "section": question.section,
    }


def _run_tutor(job: BackgroundJob) -> dict[str, Any]:
    settings = job_settings()
    action = str(job.payload["action"])
    shown, task = ACTIONS[action]
    message = str(job.payload.get("message") or "")
    points: list[dict[str, Any]] = []
    skipped = 0
    rephrased = False
    with SessionLocal() as db:
        topic = db.scalar(select(LearningTopic).where(LearningTopic.id == int(job.payload["topic_id"]), LearningTopic.user_id == job.user_id))
        if topic is None:
            raise jobs.JobError("This topic was deleted.")
        subject = f"{topic.title}. {topic.description or ''}".strip()
        history = _remembered(db, job, topic)
        content = f"Topic: {subject[:600]}\nLevel of the learner: {_level(topic)}"
        if action == "explain_mistake":
            asked, detail, source = _mistake(db, job, int(job.payload["question_id"]))
            content += f"\n{detail}"
            points = [source] if source else []
            shown = f"{shown} {asked}"
    if action != "explain_mistake":
        # A follow-up such as "why?" can only be found together with the question before it.
        earlier = next((item.content for item in reversed(history) if item.role == "learner"), "") if action == "ask" else ""
        query = f"{message} {earlier[:REMEMBERED_CHARACTERS]}".strip() if action == "ask" else subject
        try:
            passages, texts, skipped = _passages(job, topic, query[:500], settings)
        except AIError as error:
            raise jobs.JobError(str(error)) from error
        if passages:
            jobs.report_progress(job, 0, 2)
            points = _facts(job, passages, texts, subject, message)[:FEW_FACTS if action in ("example", "exercise") else MOST_FACTS]
        if action == "ask" and not points and REFERS_BACK.search(message):
            before = next((item for item in reversed(history) if item.role == "tutor"), None)
            # These were checked when they were first shown.
            points = ((before and before.details) or {}).get("points", [])
            rephrased = bool(points)

    details: dict[str, Any] = {
        "action": action, "points": points, "general": None, "exercise": None, "sample_answer": None, "label": None, "skipped": skipped,
        # Shown whenever the learner asked something and the documents gave no checked answer.
        "not_in_documents": action == "ask" and not points,
    }
    if action != "ask" or rephrased or not (points or ABOUT_OWN_PAPERS.search(message)):
        jobs.report_progress(job, 1, 2)
        if history and action != "explain_mistake":
            content += "\nEarlier in this conversation:\n" + "\n".join(
                f"{item.role}: {item.content[:REMEMBERED_CHARACTERS]}" for item in history
            )
        if points and action != "explain_mistake":
            content += "\nFacts from the learner's documents:\n" + "\n".join(f"- {point['statement']}" for point in points)
        request = f"{task} The learner wrote: {json.dumps(message, ensure_ascii=False)}" if message else task
        hindi = mostly_hindi(message or f"{topic.title} {topic.description or ''}")
        reply = _own_words(job, content[:settings.max_input_characters], request, hindi, action == "exercise")
        known = " ".join([message, *(f"{point['statement']} {point['quote']}" for point in points)])
        if isinstance(reply, Exercise):
            exercise, sample = (_whole(text, 300 if hindi else 700, content) for text in (reply.exercise, reply.sample_answer))
            # Half an exercise is of no use.
            if any(_without_other_days(text, known) != text for text in (exercise, sample)):
                raise jobs.JobError("The exercise did not agree with your document. Try again.")
            if exercise:
                details |= {"exercise": exercise, "sample_answer": sample, "label": GENERAL_LABEL}
        # The right answer was given, so there is nothing to be unsure about.
        elif isinstance(reply, Explanation) and (reply.can_answer or action == "explain_mistake"):
            if text := _without_other_days(_whole(reply.text, 600 if hindi else 1600, content), known):
                details |= {"general": text, "label": GENERAL_LABEL}
        if reply is None and not points and action != "ask":
            raise jobs.JobError("The tutor could not write a reply. Try again.")

    written = [NOT_IN_DOCUMENTS] if details["not_in_documents"] else []
    written += [point["statement"] for point in points] + [text for text in (details["general"], details["exercise"]) if text]
    with SessionLocal() as db:
        jobs.hold(db, job)
        kept = db.scalar(select(LearningTopic.id).where(
            LearningTopic.id == topic.id, LearningTopic.user_id == job.user_id,
        ).with_for_update())
        if kept is None:
            raise jobs.JobError("This topic was deleted.")
        quoted = {point["document_id"] for point in points}
        # A document may have been deleted while the model was writing. Its text must not come back.
        left = set(db.scalars(select(KnowledgeDocument.id).where(
            KnowledgeDocument.id.in_(quoted), KnowledgeDocument.user_id == job.user_id,
        ).with_for_update(read=True)))
        if quoted - left:
            raise jobs.JobError("A document used for this reply was deleted.")
        db.add(TutorMessage(user_id=job.user_id, topic_id=kept, role="learner", content=message or shown))
        db.flush()
        db.add(answer := TutorMessage(
            user_id=job.user_id, topic_id=kept, role="tutor", content="\n".join(written) or "I could not answer this.", details=details,
        ))
        db.commit()
        return {"message_id": answer.id}


jobs.HANDLERS["tutor"] = jobs.JobHandler("ai", _run_tutor)
