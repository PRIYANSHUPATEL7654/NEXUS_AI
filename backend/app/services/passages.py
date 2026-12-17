"""Splits saved documents into passages and finds the ones that match a question.

Word search works everywhere, including the hosted site. Meaning search adds
stored vectors when local AI has prepared them. Every query is limited to one
user inside the SQL itself.
"""

import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from sqlalchemy import cast, func, select
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.orm import Session

from ..database import SessionLocal
from ..models import BackgroundJob, DocumentChunk, KnowledgeDocument
from . import jobs


PASSAGE_CHARACTERS = 1200
OVERLAP_CHARACTERS = 150
CANDIDATES = 40
RANK_CONSTANT = 60  # The usual value for reciprocal rank fusion.

# Python does not count Hindi vowel signs as letters, so they are added here. Without them words break apart.
LETTER = r"(?:[^\W\d_]|[\u0900-\u0963])"
PAGE_MARKER = re.compile(r"^--- Page (\d+) ---$", re.MULTILINE)
SHEET_MARKER = re.compile(r"^--- Sheet: (.*) ---$", re.MULTILINE)
# Preferred places to end a passage, best first.
BREAKS = ("\n\n", "\n", ". ", "। ", " ")


@dataclass(frozen=True)
class Passage:
    text: str
    page_number: int | None = None
    section: str | None = None


@dataclass(frozen=True)
class FoundPassage(Passage):
    document_id: int = 0
    title: str = ""


def _parts(text: str, page_count: int | None, extraction_method: str) -> list[Passage]:
    """Separate pages or sheets using the markers that extraction wrote."""
    if extraction_method == "openpyxl":
        markers = [(match, None, match.group(1)[:255]) for match in SHEET_MARKER.finditer(text)]
    elif page_count:
        markers = []
        for match in PAGE_MARKER.finditer(text):
            # Every page has a marker, so one out of order belongs to the document's own text.
            if int(match.group(1)) == len(markers) + 1 <= page_count:
                markers.append((match, len(markers) + 1, None))
        if not markers:
            return [Passage(text, 1 if page_count == 1 else None)]
    else:
        markers = []
    if not markers:
        return [Passage(text)]

    ends = [match.start() for match, _, _ in markers[1:]] + [len(text)]
    parts = [Passage(text[match.end():end], page, sheet) for (match, page, sheet), end in zip(markers, ends, strict=True)]
    before = text[:markers[0][0].start()]
    return [Passage(before), *parts] if before.strip() else parts


def _windows(text: str) -> list[str]:
    """Cut text into overlapping passages that end at a natural break."""
    text = text.strip()
    passages, start = [], 0
    while len(text) - start > PASSAGE_CHARACTERS:
        limit = start + PASSAGE_CHARACTERS
        end = limit
        for mark in BREAKS:
            found = text.rfind(mark, start + PASSAGE_CHARACTERS // 2, limit)
            if found != -1:
                end = found + len(mark)
                break
        passages.append(text[start:end].strip())
        # Repeat a little, starting at a whole word, so a short fact on the cut stays whole in one of them.
        back = end - OVERLAP_CHARACTERS
        space = re.compile(r"\s").search(text, back, end - 1)
        start = space.end() if space else back
    passages.append(text[start:].strip())
    return [passage for passage in passages if passage]


def split_document(text: str, page_count: int | None = None, extraction_method: str = "") -> list[Passage]:
    return [
        Passage(window, part.page_number, part.section)
        for part in _parts(text, page_count, extraction_method)
        for window in _windows(part.text)
    ]


def document_parts(document: KnowledgeDocument) -> list[Passage]:
    """Return the pages or sheets of a document, or its whole text."""
    parts = _parts(document.extracted_text, document.page_count, document.extraction_method)
    return [Passage(part.text.strip(), part.page_number, part.section) for part in parts if part.text.strip()]


def index_document(db: Session, document: KnowledgeDocument) -> int:
    """Add passages for a saved document that has none. The caller commits."""
    db.flush()
    passages = split_document(document.extracted_text, document.page_count, document.extraction_method)
    db.add_all(DocumentChunk(
        user_id=document.user_id, document_id=document.id, position=position,
        page_number=passage.page_number, section=passage.section, text=passage.text,
    ) for position, passage in enumerate(passages))
    return len(passages)


def _without_passages(user_id: int | None = None):
    statement = select(KnowledgeDocument).where(
        ~select(DocumentChunk.id).where(DocumentChunk.document_id == KnowledgeDocument.id).exists(),
    )
    return statement if user_id is None else statement.where(KnowledgeDocument.user_id == user_id)


def queue_missing_passages(db: Session) -> int:
    """Queue work for documents saved before passages existed."""
    owners = db.scalars(_without_passages().with_only_columns(KnowledgeDocument.user_id).distinct()).all()
    for user_id in owners:
        jobs.enqueue(db, user_id, "index_documents", {}, f"index:{user_id}")
    db.commit()
    return len(owners)


def _run_index(job: BackgroundJob) -> dict[str, Any]:
    with SessionLocal() as db:
        waiting = db.scalars(_without_passages(job.user_id).with_only_columns(KnowledgeDocument.id)).all()
    added = 0
    for document_id in waiting:
        # One transaction per document keeps finished work if the server stops.
        with SessionLocal() as db:
            document = db.scalar(_without_passages(job.user_id).where(
                KnowledgeDocument.id == document_id,
            ).with_for_update())
            if document is not None:
                added += index_document(db, document)
            db.commit()
    return {"documents": len(waiting), "passages": added}


jobs.HANDLERS["index_documents"] = jobs.JobHandler("imports", _run_index)


def _owned(user_id: int, document_id: int | None = None):
    # Both owners are checked, so a wrong owner on either row returns nothing.
    statement = select(DocumentChunk, KnowledgeDocument.title).join(
        KnowledgeDocument, KnowledgeDocument.id == DocumentChunk.document_id,
    ).where(DocumentChunk.user_id == user_id, KnowledgeDocument.user_id == user_id)
    return statement if document_id is None else statement.where(DocumentChunk.document_id == document_id)


def _word_match(question: str) -> tuple[Any, Any]:
    """Return the condition and the rank for passages sharing words with the question."""
    # PostgreSQL joins the words with AND. A question rarely shares every word
    # with its answer, so any word may match and ranking puts the best first.
    every_word = func.plainto_tsquery("english", question)
    any_word = cast(func.replace(cast(every_word, DocumentChunk.text.type), "&", "|"), TSQUERY)
    return DocumentChunk.search_text.op("@@")(any_word), func.ts_rank(DocumentChunk.search_text, any_word)


def _by_words(db: Session, user_id: int, question: str, document_id: int | None) -> list[Any]:
    matches, rank = _word_match(question)
    return list(db.execute(
        _owned(user_id, document_id).where(matches)
        .order_by(rank.desc(), DocumentChunk.id).limit(CANDIDATES)
    ).all())


def _by_meaning(db: Session, user_id: int, vector: list[float], model: str, document_id: int | None) -> list[Any]:
    # Exact search. One person's passages are few enough that no index is needed.
    return list(db.execute(
        _owned(user_id, document_id).where(DocumentChunk.embedding_model == model)
        .order_by(DocumentChunk.embedding.cosine_distance(vector), DocumentChunk.id).limit(CANDIDATES)
    ).all())


def document_passages(db: Session, user_id: int, document_id: int) -> list[FoundPassage]:
    """Return every passage of one document, in order."""
    rows = db.execute(_owned(user_id).where(
        DocumentChunk.document_id == document_id,
    ).order_by(DocumentChunk.position)).all()
    return [_found(chunk, title) for chunk, title in rows]


def related_documents(db: Session, document: KnowledgeDocument, limit: int = 3) -> tuple[str, list[tuple[int, str]]]:
    """Return the closest other documents of the same owner, by stored vectors or by shared words."""
    chunk = DocumentChunk
    mean = func.avg(chunk.embedding, type_=chunk.embedding.type)
    own = db.execute(select(func.min(chunk.embedding_model), mean).where(
        chunk.document_id == document.id, chunk.user_id == document.user_id,
    ).having(func.count(chunk.id) == func.count(chunk.embedding_model))).one_or_none()
    if own is not None and own[1] is not None:
        rows = db.execute(select(KnowledgeDocument.id, KnowledgeDocument.title).join(
            chunk, chunk.document_id == KnowledgeDocument.id,
        ).where(
            KnowledgeDocument.user_id == document.user_id, chunk.user_id == document.user_id,
            KnowledgeDocument.id != document.id, chunk.embedding_model == own[0],
        ).group_by(KnowledgeDocument.id, KnowledgeDocument.title).order_by(
            mean.cosine_distance(own[1]), KnowledgeDocument.id,
        ).limit(limit)).all()
        if rows:
            return "meaning", [(row.id, row.title) for row in rows]

    words = Counter(re.findall(LETTER + "{4,}", document.extracted_text.lower()))
    query = " ".join([document.title, *document.tags, *(word for word, _ in words.most_common(12))])
    found = find_documents(db, document.user_id, query, limit + 1)
    return "words", [(item.document_id, item.title) for item in found if item.document_id != document.id][:limit]


def find_documents(db: Session, user_id: int, question: str, limit: int) -> list[FoundPassage]:
    """Return the best passage of each matching document, so none hides another."""
    matches, rank = _word_match(question)
    best = _owned(user_id).with_only_columns(DocumentChunk.id, rank.label("rank")).where(matches).distinct(
        DocumentChunk.document_id,
    ).order_by(DocumentChunk.document_id, rank.desc(), DocumentChunk.id).subquery()
    rows = db.execute(
        _owned(user_id).join(best, best.c.id == DocumentChunk.id).order_by(best.c.rank.desc(), DocumentChunk.id).limit(limit)
    ).all()
    return [_found(chunk, title) for chunk, title in rows]


def _found(chunk: DocumentChunk, title: str) -> FoundPassage:
    return FoundPassage(chunk.text, chunk.page_number, chunk.section, chunk.document_id, title)


def find_passages(
    db: Session, user_id: int, question: str, limit: int = 5,
    vector: list[float] | None = None, model: str | None = None, document_id: int | None = None,
) -> list[FoundPassage]:
    """Return the best passages for an answer, from all documents or one, combining word and meaning search when possible."""
    rankings = [_by_words(db, user_id, question, document_id)]
    if vector is not None and model:
        rankings.append(_by_meaning(db, user_id, vector, model, document_id))

    scores: dict[int, float] = {}
    rows: dict[int, Any] = {}
    for ranking in rankings:
        for place, row in enumerate(ranking, start=1):
            chunk = row[0]
            rows[chunk.id] = row
            scores[chunk.id] = scores.get(chunk.id, 0) + 1 / (RANK_CONSTANT + place)

    found, seen = [], set()
    for chunk_id in sorted(scores, key=lambda key: (-scores[key], key)):
        chunk, title = rows[chunk_id]
        # The same text can be saved twice. Repeats would waste the few places available.
        fingerprint = " ".join(chunk.text.lower().split())
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        found.append(_found(chunk, title))
        if len(found) == limit:
            break
    return found
