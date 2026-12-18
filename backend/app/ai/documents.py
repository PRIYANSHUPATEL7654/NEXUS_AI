"""Prepares saved documents for meaning search and answers questions about them.

The model only suggests. An answer is shown only when its quote is found, word
for word, in the passage it names.
"""

import calendar
import json
import re
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from ..database import SessionLocal
from ..models import BackgroundJob, DocumentChunk, KnowledgeDocument, User, UserProfile
from ..services import jobs
from ..services.passages import LETTER, FoundPassage, find_passages
from .config import AISettings
from .gateway import CONSENT_VERSION, allowed_settings, embed, has_consent, run_structured
from .provider import AIError


EMBED_BATCH = 16
PASSAGES_PER_ANSWER = 5
INSTRUCTION_TOKENS = 500
MIN_QUOTE_CHARACTERS = 10
# The query format recommended by the Qwen3 embedding models. Passages need none.
QUESTION_FORMAT = "Instruct: Given a question, retrieve passages that answer the question\nQuery:{}"
NOT_FOUND = "I could not find the answer in your documents."
# Straight and curly marks are treated as equal. Each swap keeps the text length.
SAME_MARKS = str.maketrans("‘’“”–— ", "''\"\"-- ")
NUMBER = re.compile(r"\d+(?:[.,:]\d+)*")
# Short words such as "the" and "is" say nothing about the subject.
WORD = re.compile(LETTER + "{4,}")
COMMON_WORDS = {"that", "this", "with", "from", "have", "been", "will", "must", "when", "what", "which", "your", "they", "there"}
TOKEN = re.compile(r"[^\W_]+")
# A small model may close its quote with a curly mark, then keep writing inside it.
BROKEN_END = re.compile(r"[\"”]\s*\}")
SENTENCE_END = re.compile(r"[.!?:]\s*[\"']?\s*$")
# Written with a capital, but not the name of a person, place or thing.
NOT_NAMES = {name.lower() for name in (*calendar.day_name, *calendar.month_name, "I", "Yes", "No") if name}


class Point(BaseModel):
    statement: str = Field(max_length=400, description="One short fact that helps answer the question")
    passage: int = Field(description="The number of the passage that states this fact")
    # The limits stop a small model that has started repeating itself.
    quote: str = Field(max_length=400, description="The exact words from that passage, copied without changes")


class DocumentAnswer(BaseModel):
    answered: bool = Field(description="False when the passages do not contain the answer")
    points: list[Point] = Field(max_length=4)


def _waiting(user_id: int, model: str):
    return (
        DocumentChunk.user_id == user_id,
        or_(DocumentChunk.embedding_model.is_(None), DocumentChunk.embedding_model != model),
    )


def _meaning_settings() -> AISettings | None:
    """Return settings only when this server may use meaning search."""
    try:
        settings = allowed_settings()
    except AIError:
        return None
    return settings if settings.embedding_model else None


def queue_embeddings(db: Session, user: User) -> bool:
    """Prepare any passages without a vector. Does nothing when AI may not be used."""
    settings = _meaning_settings()
    if settings is None or not has_consent(user):
        return False
    active = db.scalar(select(BackgroundJob.id).where(
        BackgroundJob.user_id == user.id, BackgroundJob.kind == "embed_documents",
        BackgroundJob.status.in_(jobs.ACTIVE),
    ).limit(1))
    if active is not None:
        return False
    queued = _queue_batch(db, user.id, settings.embedding_model)
    db.commit()
    if queued:
        jobs.wake("ai")
    return queued


def _queue_batch(db: Session, user_id: int, model: str) -> bool:
    first = db.scalar(select(func.min(DocumentChunk.id)).where(*_waiting(user_id, model)))
    if first is None:
        return False
    jobs.enqueue(db, user_id, "embed_documents", {}, f"embed:{user_id}:{first}")
    return True


def _run_embed(job: BackgroundJob) -> dict[str, Any]:
    """Prepare one small batch, then queue the next, so a question never waits long."""
    settings = _meaning_settings()
    if settings is None:
        raise jobs.JobError("Local AI was turned off before this could run.")
    model = settings.embedding_model
    with SessionLocal() as db:
        batch = db.execute(select(DocumentChunk.id, DocumentChunk.text).where(
            *_waiting(job.user_id, model),
        ).order_by(DocumentChunk.id).limit(EMBED_BATCH)).all()
    if not batch:
        return {"passages": 0}
    try:
        vectors = embed(job.user_id, "document_index", [row.text for row in batch])
    except AIError as error:
        raise jobs.JobError(str(error)) from error

    saved = 0
    with SessionLocal() as db:
        # Locked, so withdrawing consent at this moment also removes these vectors.
        consent = db.scalar(select(UserProfile.ai_consent_version).where(
            UserProfile.user_id == job.user_id,
        ).with_for_update())
        if consent == CONSENT_VERSION:
            for row, vector in zip(batch, vectors, strict=True):
                saved += db.execute(update(DocumentChunk).where(
                    DocumentChunk.id == row.id, DocumentChunk.user_id == job.user_id,
                ).values(embedding=vector, embedding_model=model)).rowcount
            _queue_batch(db, job.user_id, model)
        db.commit()
    return {"passages": saved}


def question_vector(user_id: int, question: str) -> tuple[list[float] | None, str | None]:
    """Return the question's vector, or nothing when only word search is possible."""
    settings = _meaning_settings()
    if settings is None:
        return None, None
    with SessionLocal() as db:
        ready = db.scalar(select(DocumentChunk.id).where(
            DocumentChunk.user_id == user_id, DocumentChunk.embedding_model == settings.embedding_model,
        ).limit(1))
    if ready is None:
        return None, None
    try:
        return embed(user_id, "document_search", [QUESTION_FORMAT.format(question)])[0], settings.embedding_model
    except AIError as error:
        if error.code == "no_consent":
            raise
        return None, None


def _tokens(text: str) -> float:
    """Estimate on the high side. Hindi needs about three times as many tokens per letter as English."""
    plain = sum(letter.isascii() for letter in text)
    return plain / 3 + (len(text) - plain)


def fitting(passages: list[FoundPassage], settings: AISettings) -> list[FoundPassage]:
    """Return the first passages that fit. Ollama would cut a longer text without saying so."""
    characters = settings.max_input_characters
    tokens = settings.context_tokens - settings.max_output_tokens - INSTRUCTION_TOKENS
    kept: list[FoundPassage] = []
    for passage in passages:
        characters -= len(passage.text) + len(passage.title) + 40
        tokens -= _tokens(passage.text) + _tokens(passage.title) + 12
        if characters < 0 or tokens < 0:
            break
        kept.append(passage)
    return kept


def source_quote(quote: str, passage: str) -> str | None:
    """Return the passage's own words when the quote really appears in it."""
    # Small models sometimes write a line break as the two characters \\ and n.
    quote = BROKEN_END.split(quote)[0].replace("\\n", " ").translate(SAME_MARKS).strip(" \t\r\n\"'.…")
    if len(" ".join(quote.split())) < MIN_QUOTE_CHARACTERS:
        return None
    match = find_words(quote, passage)
    return passage[match.start():match.end()] if match else None


def find_words(words: str, text: str) -> re.Match | None:
    pattern = r"(?<!\w)" + r"\s+".join(re.escape(word) for word in words.translate(SAME_MARKS).split()) + r"(?!\w)"
    return re.search(pattern, text.translate(SAME_MARKS), re.IGNORECASE)


def contains(words: str, text: str) -> bool:
    """Report whether the exact words appear in the text, ignoring capitals and spacing."""
    return bool(words.split()) and find_words(words, text) is not None


def supported(statement: str, quote: str, question: str, source: str) -> bool:
    """Check that the numbers, subject and names of a statement come from its source."""
    return (
        not numbers(statement) - numbers(quote) - numbers(question)
        and _about_the_quote(statement, quote, question)
        and _names_are_in_source(statement, question, source)
    )


def numbers(text: str) -> set[str]:
    return {number.replace(",", "") for number in NUMBER.findall(text)}


def _subjects(text: str) -> set[str]:
    """Return the start of each meaningful word, so "repair" matches "repairs"."""
    return {word[:5] for word in WORD.findall(text.lower()) if word not in COMMON_WORDS}


def _about_the_quote(statement: str, quote: str, question: str) -> bool:
    """A real quote proves nothing when the statement is about something else."""
    words, quoted = _subjects(statement), _subjects(quote)
    if not words:
        return True
    shared = bool(words & quoted or numbers(statement) & numbers(quote))
    return shared and 2 * len(words & (quoted | _subjects(question))) >= len(words)


def _names(text: str) -> tuple[set[str], set[str]]:
    """Return capitalised words inside sentences, and those that only start one.

    Words in full capitals are skipped, because most are abbreviations such as RAM.
    """
    inside, starting = set(), set()
    for token in TOKEN.finditer(text):
        word = token.group()
        if word[0].isupper() and not word.isupper() and word.lower().removesuffix("s") not in {name.removesuffix("s") for name in NOT_NAMES}:
            before = text[:token.start()]
            first = not before.strip(" \"'") or SENTENCE_END.search(before)
            (starting if first else inside).add(word.lower())
    return inside, starting


def _names_are_in_source(statement: str, question: str, source: str) -> bool:
    """The model sometimes gives a general fact as if it were about the person in the question."""
    inside, starting = _names(statement)
    # The first word of any sentence has a capital, so it counts only when the question uses it as a name.
    names = inside | (starting & _names(question)[0])
    known = {word.lower().removesuffix("s") for word in TOKEN.findall(source)}
    return all(name.removesuffix("s") in known for name in names)


def checked_points(
    points: list[Point], passages: list[FoundPassage], question: str, sources: dict[int, str] | None = None,
) -> list[dict[str, Any]]:
    """Keep only points supported by a real quote with the same numbers, subject and names.

    Names may appear anywhere in the document, because a lease names its tenant
    once. sources holds the full text of each document.
    """
    kept = []
    for point in points:
        if not 1 <= point.passage <= len(passages) or not point.statement.strip(" ?") or point.statement.strip().endswith("?"):
            continue
        passage = passages[point.passage - 1]
        quote = source_quote(point.quote, passage.text)
        source = (sources or {}).get(passage.document_id, passage.text)
        if quote is None or not supported(point.statement, quote, question, f"{passage.title}\n{source}"):
            continue
        kept.append({
            "statement": point.statement.strip(), "quote": quote, "document_id": passage.document_id,
            "title": passage.title, "page_number": passage.page_number, "section": passage.section,
        })
    return kept


def _not_found(search: str, removed: int = 0) -> dict[str, Any]:
    return {"answered": False, "message": NOT_FOUND, "points": [], "removed": removed, "search": search}


def _run_question(job: BackgroundJob) -> dict[str, Any]:
    question = str(job.payload["question"])
    try:
        settings = allowed_settings()
        vector, model = question_vector(job.user_id, question)
        search = "words" if vector is None else "words_and_meaning"
        with SessionLocal() as db:
            found = find_passages(db, job.user_id, question, PASSAGES_PER_ANSWER, vector, model)
        passages = fitting(found, settings)
        if not found:
            return _not_found(search)
        if not passages:
            raise AIError("input_too_long", "The local AI text limit is too small to read a passage.")
        answer = run_structured(
            job.user_id, "document_question",
            "Answer the question using only the numbered passages. Do not use anything else you know. "
            "For every fact, give the passage number and copy the exact words that state it. "
            "If the passages do not contain the answer, set answered to false and leave points empty.",
            "\n\n".join(
                f"[Passage {number}] {passage.title}\n{passage.text}" for number, passage in enumerate(passages, start=1)
            ),
            DocumentAnswer, json.dumps(question, ensure_ascii=False),
        )
    except AIError as error:
        raise jobs.JobError(str(error)) from error

    with SessionLocal() as db:
        sources = dict(db.execute(select(KnowledgeDocument.id, KnowledgeDocument.extracted_text).where(
            KnowledgeDocument.user_id == job.user_id, KnowledgeDocument.id.in_({item.document_id for item in passages}),
        )).tuples().all())
    points = checked_points(answer.points, passages, question, sources) if answer.answered else []
    removed = len(answer.points) - len(points) if answer.answered else 0
    if not points:
        return _not_found(search, removed)
    return {"answered": True, "message": "", "points": points, "removed": removed, "search": search}


jobs.HANDLERS["embed_documents"] = jobs.JobHandler("ai", _run_embed)
jobs.HANDLERS["document_question"] = jobs.JobHandler("ai", _run_question)
