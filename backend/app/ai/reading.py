"""Reads whole documents with local AI: summaries, details and explained differences.

A document is read in parts, because it rarely fits into one request. The model
writes only facts and values. Code finds the sentence that supports each one, and
hides it when there is none. A small model is slow and unreliable at copying quotes.
"""

import re
from dataclasses import replace
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import SessionLocal
from ..knowledge_schemas import MAX_TAGS
from ..models import BackgroundJob, DocumentDetail, KnowledgeDocument, KnowledgeSummary
from ..services import jobs
from ..services.comparison import SENTENCE, Change, Comparison, compare
from ..services.passages import LETTER, FoundPassage, document_parts, document_passages
from ..services.written_dates import WRITTEN_DATE, deadlines_in, events_in, read_date
from .config import AISettings
from .documents import Point, checked_points, contains, fitting, supported
from .gateway import allowed_settings, run_structured
from .planted import GAP, clean_passages
from .provider import AIError


PASSAGES_PER_PART = 5
# About 100,000 characters. A longer document is read from the start and the rest is reported.
MAX_PARTS = 20
POINTS_PER_PART = 5
SUMMARY_POINTS = {"short": 5, "key_insights": 8, "detailed": 12, "revision_notes": 14}
FOCUS = {
    "short": "the most important facts",
    "detailed": "the important facts, including amounts, dates and conditions",
    "revision_notes": "facts and definitions worth learning",
    "key_insights": "results, decisions and consequences",
}
MAX_EXPLANATIONS = 6
FACT_LIMIT = 300
QUOTE_LIMIT = 600
# A bank statement has hundreds of amounts. The rest is counted and reported.
MAX_ADDED_DETAILS = 30
# A sentence that starts like this needs the one before it.
NEEDS_PREVIOUS = re.compile(r"(?:it|they|he|she|this|these|that|those|if it|if they)\b", re.IGNORECASE)
# Failures that affect only one part. Anything else would fail for every part.
PART_FAILURES = {"invalid_output", "input_too_long"}
CHANGE_WORDS = re.compile(
    r"\b(?:first|second|documents?|versions?|increased?|decreased?|raised|reduced|changed?|unchanged|shifted|moved|extended|"
    r"remain(?:s|ed|ing)?|whereas|while|both|only|instead|longer|shorter|higher|lower|added|removed|previously|same)\b",
    re.IGNORECASE,
)
# A tag that fits any document does not help to find one.
EMPTY_TAGS = {
    "document", "documents", "information", "details", "text", "page", "file", "general", "other", "work", "payment", "notice",
    "सूचना", "जानकारी", "दस्तावेज़", "दस्तावेज",
}
MAX_LABELS = 3
EAST_ASIAN = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
HINDI_LETTER = re.compile(r"[\u0900-\u097f]")
WRITTEN_AMOUNT = re.compile(r"(?:(?:[₹$€£]|\b[Rr]s\.?)\s?)?(?<![\d.,])(\d[\d,]*\d|\d)(?![\d]|[.,]\d)")
# An amount that code can recognise without AI, because its currency is written.
_AMOUNT = r"\d(?:[\d,]*\d)?(?:\.\d+)?(?!\d)"
MONEY = re.compile(
    rf"(?:[₹$€£]|\b(?:[Rr]s\.?|INR|USD|EUR))\s?{_AMOUNT}(?:\s(?:lakh|crore|million|लाख|करोड़)(?!\w))?"
    rf"|(?<![\d.,]){_AMOUNT}\s(?:rupees|dollars|euros|रुपये|रुपए|रुपया)(?!\w)",
)
LETTERS = re.compile(LETTER + "+")


class Fact(BaseModel):
    passage: int = Field(description="The number of the passage that states it")
    statement: str = Field(max_length=FACT_LIMIT, description="One fact in one short sentence")


class SummaryFacts(BaseModel):
    facts: list[Fact] = Field(max_length=POINTS_PER_PART)


class Choice(BaseModel):
    chosen: list[int] = Field(max_length=20, description="Numbers of the chosen statements, most important first")


class Detail(BaseModel):
    kind: Literal["person", "organisation", "amount", "date", "deadline"]
    passage: int = Field(description="The number of the passage that contains it")
    value: str = Field(max_length=120, description="One single name, amount or date, exactly as written")
    # Ollama writes fields in alphabetical order. This one must come after the value it explains.
    value_purpose: str = Field(max_length=100, description="What this value is, such as: late fee, start of the lease, building manager")


class Details(BaseModel):
    details: list[Detail] = Field(max_length=15)


class Labels(BaseModel):
    labels: list[str] = Field(max_length=MAX_LABELS, description="One or two words each")


class Explanation(BaseModel):
    pair: int
    explanation: str = Field(max_length=300, description="One sentence about what changed")


class Explanations(BaseModel):
    explanations: list[Explanation] = Field(max_length=MAX_EXPLANATIONS)


def mostly_hindi(text: str) -> bool:
    return len(HINDI_LETTER.findall(text)) > len(text) / 3


def foreign(text: str, source: str = "") -> bool:
    """Report Chinese, Japanese or Korean letters that the source does not use. The local model sometimes slips into them."""
    return bool(EAST_ASIAN.search(text)) and not EAST_ASIAN.search(source)


def job_settings() -> AISettings:
    try:
        return allowed_settings()
    except AIError as error:
        raise jobs.JobError(str(error)) from error


def _parts(passages: list[FoundPassage], settings: AISettings) -> list[list[FoundPassage]]:
    parts = []
    while passages:
        part = fitting(passages[:PASSAGES_PER_PART], settings)
        if not part:
            raise jobs.JobError("The local AI text limit is too small to read a passage.")
        parts.append(part)
        passages = passages[len(part):]
    return parts


def load_document(job: BackgroundJob) -> tuple[AISettings, list[list[FoundPassage]], str, int]:
    """Return the parts to read and the text, both without sentences written for an AI."""
    settings = job_settings()
    document_id = int(job.payload["document_id"])
    with SessionLocal() as db:
        text = db.scalar(select(KnowledgeDocument.extracted_text).where(
            KnowledgeDocument.id == document_id, KnowledgeDocument.user_id == job.user_id,
        ))
        passages = document_passages(db, job.user_id, document_id)
    if not text or not passages:
        raise jobs.JobError("This document has no text to read.")
    passages, text, skipped = clean_passages(passages, text)
    if not passages:
        raise jobs.JobError("This document has only text written for an AI, so it was not read.")
    return settings, _parts(passages, settings), text, skipped


def ask_part(job: BackgroundJob, feature: str, instructions: str, part: list[FoundPassage], schema, task: str):
    """Return the reply for one part, or nothing when only this part failed."""
    content = "\n\n".join(f"[Passage {number}] {item.title}\n{item.text}" for number, item in enumerate(part, start=1))
    try:
        return run_structured(job.user_id, feature, instructions, content, schema, task)
    except AIError as error:
        if error.code in PART_FAILURES:
            return None
        raise jobs.JobError(str(error)) from error


def _coverage(parts: list, read: list, failed: int) -> dict[str, Any]:
    pages = [item.page_number for part in read for item in part if item.page_number]
    return {
        "parts": len(parts), "parts_read": len(read) - failed, "parts_failed": failed,
        "last_page": max(pages) if pages and len(read) < len(parts) else None,
    }


def _lock_document(db: Session, job: BackgroundJob) -> KnowledgeDocument:
    """Make sure the job was not cancelled and the document stays until its results are saved."""
    jobs.hold(db, job)
    document = db.scalar(select(KnowledgeDocument).where(
        KnowledgeDocument.id == int(job.payload["document_id"]), KnowledgeDocument.user_id == job.user_id,
    ).with_for_update())
    if document is None:
        raise jobs.JobError("This document was deleted.")
    return document


# Summaries


def _run_summary(job: BackgroundJob) -> dict[str, Any]:
    settings, parts, text, skipped = load_document(job)
    kind = str(job.payload["summary_type"])
    target = SUMMARY_POINTS[kind]
    read = parts[:MAX_PARTS]
    per_part = max(2, min(POINTS_PER_PART, -(-target * 3 // (2 * len(read)))))
    points: list[dict[str, Any]] = []
    removed = failed = supported_facts = 0
    for number, part in enumerate(read):
        jobs.report_progress(job, number, len(read))
        reply = ask_part(
            job, "summary",
            "Pick facts from the numbered passages of one document. Use only the passages. "
            "Each item holds one fact in one short sentence, with the number of its passage. "
            "Keep names, numbers and dates exactly as written.",
            part, SummaryFacts, f"List the {per_part} most useful facts. Choose {FOCUS[kind]}.",
        )
        if reply is None:
            failed += 1
            continue
        offered = [single for fact in reply.facts[:per_part] for single in _single_facts(fact)]
        kept = [point for fact in offered if (point := with_source(fact, part, text))]
        removed += len(offered) - len(kept)
        supported_facts += len(kept)
        points += kept + _missed_deadlines(kept, part)
    if failed == len(read):
        raise jobs.JobError("Local AI could not read this document. Try again, or use a basic summary.")
    points = _without_repeats(points)
    # Deadlines found by code alone are not a summary.
    if not supported_facts:
        raise jobs.JobError("Local AI found nothing it could support with a quote. Try a basic summary.")
    more_deadlines = 0
    if len(points) > target:
        chosen = _most_important(job, points, target)
        more_deadlines = sum(bool(_deadlines_of(point)) for point in points) - sum(bool(_deadlines_of(point)) for point in chosen)
        points = chosen

    with SessionLocal() as db:
        document = _lock_document(db, job)
        summary = KnowledgeSummary(
            user_id=job.user_id, document_id=document.id, summary_type=kind,
            content="\n".join(f"• {point['statement']}" for point in points),
            generation_method=f"local_ai:{settings.model}"[:50],
            details={"points": [
                {key: point[key] for key in ("statement", "quote", "page_number", "section")} for point in points
            ], "removed": removed, "more_deadlines": more_deadlines, "skipped": skipped, **_coverage(parts, read, failed)},
        )
        db.add(summary)
        db.commit()
        return {"summary_id": summary.id}


def _single_facts(fact: Fact) -> list[Fact]:
    """Split a long fact, so that every sentence needs its own support."""
    sentences: list[str] = []
    for sentence in filter(None, SENTENCE.split(fact.statement.strip())):
        if sentences and NEEDS_PREVIOUS.match(sentence):
            sentences[-1] += f" {sentence}"
        else:
            sentences.append(sentence)
    # The length limit can stop the model in the middle of a sentence.
    if len(sentences) > 1 and len(fact.statement) >= FACT_LIMIT - 5 and sentences[-1][-1] not in ".!?।":
        sentences.pop()
    return [Fact.model_construct(passage=fact.passage, statement=sentence) for sentence in sentences]


def split_sentences(text: str) -> list[str]:
    """Return the sentences of a passage. One that starts with "it" keeps the sentence before it."""
    found, start = [], 0
    for match in [*SENTENCE.finditer(text), None]:
        end = match.start() if match else len(text)
        sentence = text[start:end].strip()
        if sentence and found and found[-1] != GAP and NEEDS_PREVIOUS.match(sentence):
            place = text.rindex(found[-1], 0, start)
            found[-1] = text[place:end].strip()
        elif sentence:
            found.append(sentence)
        start = match.end() if match else end
    return [sentence for sentence in found if sentence != GAP]


def _deadlines_of(point: dict[str, Any]) -> set[str]:
    """Return the deadlines a point really mentions, even when it words them differently from its quote."""
    quoted = [value for value in deadlines_in(point["quote"]) if contains(value, point["statement"])]
    return {" ".join(value.lower().split()) for value in [*quoted, *deadlines_in(point["statement"])]}


def _missed_deadlines(points: list[dict[str, Any]], part: list[FoundPassage]) -> list[dict[str, Any]]:
    """Add the document's own sentence for each deadline the model left out."""
    known = {value for point in points for value in _deadlines_of(point)}
    added = []
    for passage in part:
        for sentence in split_sentences(passage.text):
            values = [value for value in deadlines_in(sentence) if " ".join(value.lower().split()) not in known]
            if not values:
                continue
            known.update(" ".join(value.lower().split()) for value in values)
            if len(sentence) > FACT_LIMIT:
                # A table may have no full stops. Keep the words around the date.
                place = sentence.index(values[0])
                start = max(0, place - 150)
                sentence = sentence[start:place + len(values[0]) + 80]
                sentence = re.sub(r"^\S*\s+|\s+\S*$", "", sentence) if start else re.sub(r"\s+\S*$", "", sentence)
            added.append({
                "statement": " ".join(sentence.split()), "quote": sentence, "document_id": passage.document_id,
                "title": passage.title, "page_number": passage.page_number, "section": passage.section,
            })
    return added


def with_source(fact: Fact, part: list[FoundPassage], text: str) -> dict[str, Any] | None:
    """Find the sentences that support a fact, first in the passage the model named."""
    for passage in nearest_first(part, fact.passage):
        if point := _best_quote(fact, passage, text):
            return point
    return None


def nearest_first(part: list[FoundPassage], number: int) -> list[FoundPassage]:
    """A small model is sometimes one passage off. The text decides, not the number."""
    return [item for _, item in sorted(enumerate(part, start=1), key=lambda pair: abs(pair[0] - number))]


def _best_quote(fact: Fact, passage: FoundPassage, text: str) -> dict[str, Any] | None:
    """Return the one to three neighbouring sentences that support a fact best."""
    ends = [0, *(match.end() for match in SENTENCE.finditer(passage.text)), len(passage.text)]
    words, best = stems(fact.statement), None
    for size in (1, 2, 3):
        for first in range(len(ends) - size):
            quote = passage.text[ends[first]:ends[first + size]].strip()[:QUOTE_LIMIT]
            point = Point.model_construct(statement=fact.statement, passage=1, quote=quote)
            kept = checked_points([point], [passage], "", {passage.document_id: text})
            # A longer quote must support clearly more, so most facts keep one sentence.
            score = len(words & stems(quote)) - size
            if kept and GAP not in quote and (best is None or score > best[0]):
                best = score, kept[0]
    return best[1] if best else None


def stems(text: str) -> set[str]:
    return {word[:5] for word in LETTERS.findall(text.lower())} | set(re.findall(r"\d+", text))


def _without_repeats(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Passages overlap a little, so the same fact can be found twice."""
    kept, seen = [], set()
    for point in points:
        statement = " ".join(point["statement"].lower().split()).strip(". ")
        if statement not in seen:
            kept.append(point)
        seen.add(statement)
    return kept


def _most_important(job: BackgroundJob, points: list[dict[str, Any]], target: int) -> list[dict[str, Any]]:
    """Let the model choose by number only, so it cannot change a checked statement.

    Deadlines are kept first, because missing one costs the most. One place always stays for other facts.
    """
    deadlines = [index for index, point in enumerate(points) if _deadlines_of(point)][:target - 1]
    chosen: list[int] = list(deadlines)
    try:
        reply = run_structured(
            job.user_id, "summary", "Choose the statements that matter most in a summary of one document.",
            "\n".join(f"{number}. {point['statement']}" for number, point in enumerate(points, start=1)),
            Choice, f"Choose the {target} most important statements.",
        )
        chosen = list(dict.fromkeys(
            [*deadlines, *(number - 1 for number in reply.chosen if 1 <= number <= len(points))]
        ))[:target]
    except AIError as error:
        if error.code not in PART_FAILURES:
            raise jobs.JobError(str(error)) from error
    # Missing places are filled evenly, so the end of a document is not left out.
    for index in [*(place * len(points) // target for place in range(target)), *range(len(points))]:
        if len(chosen) >= target:
            break
        if index not in chosen:
            chosen.append(index)
    return [points[index] for index in sorted(chosen)]


# Details


def _sentence_with(value: str, about: str, text: str) -> str | None:
    """Return the sentence that holds the value. If several do, take the one closest to what it is about."""
    words = stems(about)
    # The second check compares whole numbers, so ₹18 is not found in ₹18,000.
    found = [item for item in SENTENCE.split(text) if contains(value, item) and supported(value, item, "", item)]
    return max(found, key=lambda item: len(words & stems(item)), default=None)


def _as_written(amount: str, text: str) -> str:
    """Find an amount such as 1840000 that the document writes as ₹18,40,000."""
    plain = amount.replace(",", "")
    if plain.isdecimal():
        for match in WRITTEN_AMOUNT.finditer(text):
            if match.group(1).replace(",", "") == plain:
                return match.group().strip()
    return amount


def _checked_detail(item: Detail, part: list[FoundPassage], text: str) -> dict[str, Any] | None:
    about = " ".join(item.value_purpose.split())
    for passage in nearest_first(part, item.passage):
        value = " ".join(item.value.split()).strip(" .,;:")
        if item.kind == "amount":
            value = _as_written(value, passage.text)
        quote = _sentence_with(value, about, passage.text)
        if quote is not None:
            break
    else:
        return None
    if item.kind == "amount" and not any(letter.isdigit() for letter in value):
        return None
    if item.kind in {"person", "organisation"} and not any(letter.isalpha() for letter in value):
        return None
    # "The last Friday of the month" is a real deadline. The owner chooses its date.
    if item.kind == "date" and not any(letter.isdigit() for letter in value):
        return None
    if not stems(about) - stems(value) - {item.kind[:5]} or not supported(about, quote, "", f"{passage.title}\n{text}"):
        about = ""
    kind = item.kind
    # The model often finds a deadline but lists it as an ordinary date.
    if kind == "date" and any(contains(value, limit) for limit in deadlines_in(quote)):
        kind = "deadline"
    # It also calls the day something starts or closes a deadline.
    elif kind == "deadline" and any(contains(value, event) for event in events_in(quote)):
        kind = "date"
    return {
        "kind": kind, "value": value, "about": about, "quote": quote.strip(),
        "page_number": passage.page_number, "section": passage.section,
        "due_date": read_date(value) if kind == "deadline" else None,
    }


def _plain(value: str) -> str:
    """Compare amounts by their number and dates by their words."""
    number = re.search(r"\d[\d,]*(?:\.\d+)?", value)
    return number.group().replace(",", "") if number else ""


def _missed_details(found: list[dict[str, Any]], part: list[FoundPassage]) -> list[dict[str, Any]]:
    """Add written amounts and dates that the model left out. The sentence says what they are."""
    amounts = {_plain(item["value"]) for item in found if item["kind"] == "amount"}
    dates = {" ".join(item["value"].lower().split()) for item in found if item["kind"] in {"date", "deadline"}}
    deadlines = {" ".join(item["value"].lower().split()) for item in found if item["kind"] == "deadline"}
    added = []
    for passage in part:
        for sentence in split_sentences(passage.text):
            limits = {" ".join(value.lower().split()) for value in deadlines_in(sentence)}
            values = [("amount", match.group()) for match in MONEY.finditer(sentence)]
            values += [("date", match.group()) for match in WRITTEN_DATE.finditer(sentence)]
            for kind, value in values:
                key = _plain(value) if kind == "amount" else " ".join(value.lower().split())
                if kind == "date" and key in limits:
                    kind = "deadline"
                known = {"amount": amounts, "date": dates, "deadline": deadlines}[kind]
                if key in known:
                    continue
                known.add(key)
                if kind == "deadline":
                    dates.add(key)
                added.append({
                    "kind": kind, "value": " ".join(value.split()), "about": "", "quote": sentence[:QUOTE_LIMIT],
                    "page_number": passage.page_number, "section": passage.section,
                    "due_date": read_date(value) if kind == "deadline" else None,
                })
    return added


def _detail_key(kind: str, value: str, about: str) -> tuple[str, str, str]:
    """A name is listed once. The same amount or date can mean several things."""
    return kind, value.lower(), "" if kind in {"person", "organisation"} else about.lower()


def _tags(job: BackgroundJob, parts: list[list[FoundPassage]], text: str, settings: AISettings) -> list[str]:
    """Ask once about the whole document, because one part does not show what matters in all of it."""
    starts = [
        replace(item, text=" ".join(split_sentences(item.text)[:2])[:FACT_LIMIT]) for part in parts for item in part
    ]
    reply = ask_part(
        job, "details",
        "You label documents so that their owner can find them again. The passages show how each section of one document starts. "
        "Use only the passages.",
        fitting(starts, settings), Labels,
        f"Give 2 or {MAX_LABELS} labels for the whole document, each one or two words, best first: what kind of document it is, such "
        "as lease, recipe or minutes, and what it is mainly about. Leave out small side subjects and words that fit any document."
        + (" Write the labels in Hindi." if mostly_hindi(text) else ""),
    )
    title = parts[0][0].title
    words = {word[:4] for word in LETTERS.findall(f"{title}\n{text}".lower())}
    tags: list[str] = []
    for label in reply.labels if reply else []:
        tag = " ".join(label.lower().split()).strip(" .,;:")
        # A good label may use a word of its own, such as "lending" for a library that lends.
        known = [word for word in LETTERS.findall(tag) if word[:4] in words]
        if known and len(tag.split()) <= 3 and len(tag) <= 50 and tag not in EMPTY_TAGS and tag not in tags:
            tags.append(tag)
    return tags


def _run_details(job: BackgroundJob) -> dict[str, Any]:
    settings, parts, text, skipped = load_document(job)
    read = parts[:MAX_PARTS]
    found: dict[tuple[str, str, str], dict[str, Any]] = {}
    removed = failed = added = left_out = 0
    for number, part in enumerate(read):
        jobs.report_progress(job, number, len(read) + 1)
        reply = ask_part(
            job, "details",
            "Find details in the numbered passages of one document. Use only the passages. Copy every value exactly. "
            "Each item holds one value only, so three amounts are three items. Say what each value is. "
            "A deadline is a date by which somebody must do something. Use date for any other date.",
            part, Details,
            "List every person, organisation, amount, date and deadline, each as its own item.",
        )
        if reply is None:
            failed += 1
            continue
        for item in reply.details:
            detail = _checked_detail(item, part, text)
            if detail is None:
                removed += 1
            else:
                key = _detail_key(detail["kind"], detail["value"], detail["about"])
                # One sentence gives one deadline, even when the model describes it twice.
                if detail["kind"] != "deadline" or not any(
                    (old["kind"], old["value"].lower(), old["quote"]) == ("deadline", detail["value"].lower(), detail["quote"])
                    for old in found.values()
                ):
                    found.setdefault(key, detail)
        for detail in _missed_details(list(found.values()), part):
            if added < MAX_ADDED_DETAILS:
                found.setdefault(_detail_key(detail["kind"], detail["value"], ""), detail)
                added += 1
            else:
                left_out += 1
    if failed == len(read):
        raise jobs.JobError("Local AI could not read this document. Try again later.")
    jobs.report_progress(job, len(read), len(read) + 1)
    tags = _tags(job, read, text, settings)
    # The same words are sometimes listed under two kinds. The more exact kind is kept.
    exact = {(kind, value) for kind, value, _ in found}
    found = {
        key: detail for key, detail in found.items()
        if not (key[0] == "date" and ("deadline", key[1]) in exact)
        and not (key[0] == "person" and ("organisation", key[1]) in exact)
    }

    with SessionLocal() as db:
        document = _lock_document(db, job)
        # Choices the owner made are kept. Only old suggestions are replaced.
        db.execute(delete(DocumentDetail).where(
            DocumentDetail.document_id == document.id, DocumentDetail.status == "suggested",
        ))
        decided = {
            _detail_key(row.kind, row.value, row.about)
            for row in db.scalars(select(DocumentDetail).where(DocumentDetail.document_id == document.id))
        }
        if len(document.tags) < MAX_TAGS:
            for tag in tags:
                if tag not in document.tags:
                    found[("tag", tag, "")] = {"kind": "tag", "value": tag}
        new = [detail for key, detail in found.items() if key not in decided]
        db.add_all(DocumentDetail(user_id=job.user_id, document_id=document.id, **detail) for detail in new)
        try:
            db.commit()
        except IntegrityError as error:
            raise jobs.JobError("The details changed while this ran. Try again.") from error
    return {"found": len(new), "removed": removed, "left_out": left_out, "skipped": skipped, **_coverage(parts, read, failed)}


# Comparison


def compare_documents(
    db: Session, user_id: int, first_id: int, second_id: int,
) -> tuple[Comparison, dict[int, KnowledgeDocument]]:
    rows = {row.id: row for row in db.scalars(select(KnowledgeDocument).where(
        KnowledgeDocument.user_id == user_id, KnowledgeDocument.id.in_([first_id, second_id]),
    ))}
    if len(rows) != 2:
        raise LookupError("Choose two of your documents")
    return compare(document_parts(rows[first_id]), document_parts(rows[second_id])), rows


def comparison_result(
    comparison: Comparison, first_title: str, second_title: str, explanations: dict[int, str] | None = None,
) -> dict[str, Any]:
    def shown(item) -> dict[str, Any]:
        return {"quote": item.text, "page_number": item.page_number, "section": item.section}

    return {
        "first_title": first_title, "second_title": second_title, "complete": comparison.complete,
        "differences": [{
            "kind": change.kind, "first": shown(change.first), "second": shown(change.second),
            "explanation": (explanations or {}).get(index),
        } for index, change in enumerate(comparison.changes)],
        "only_in_first": [shown(item) for item in comparison.only_in_first],
        "only_in_second": [shown(item) for item in comparison.only_in_second],
    }


def _explain(job: BackgroundJob, changes: list[Change], settings: AISettings) -> dict[int, str]:
    blocks: list[str] = []
    for change in changes[:MAX_EXPLANATIONS]:
        block = f"[Pair {len(blocks) + 1}]\nFirst document: {change.first.text}\nSecond document: {change.second.text}"
        if not fitting([FoundPassage("\n\n".join([*blocks, block]))], settings):
            break
        blocks.append(block)
    if not blocks:
        return {}
    try:
        reply = run_structured(
            job.user_id, "comparison",
            "Each numbered pair shows one sentence from the first document and its version in the second document. "
            "Use only these sentences.",
            "\n\n".join(blocks), Explanations,
            "For each pair, say in one sentence what changed from the first to the second.",
        )
    except AIError as error:
        if error.code in PART_FAILURES:
            return {}
        raise jobs.JobError(str(error)) from error
    explanations: dict[int, str] = {}
    for item in reply.explanations:
        if 1 <= item.pair <= len(blocks) and item.explanation.strip():
            change = changes[item.pair - 1]
            both = f"{change.first.text}\n{change.second.text}"
            # Words that only describe a change are not expected in either document.
            if supported(CHANGE_WORDS.sub(" ", item.explanation), both, "", both):
                explanations.setdefault(item.pair - 1, item.explanation.strip())
    return explanations


def _run_compare(job: BackgroundJob) -> dict[str, Any]:
    settings = job_settings()
    first_id, second_id = int(job.payload["first_id"]), int(job.payload["second_id"])
    with SessionLocal() as db:
        try:
            comparison, rows = compare_documents(db, job.user_id, first_id, second_id)
        except LookupError as error:
            raise jobs.JobError("One of these documents was deleted.") from error
        titles = rows[first_id].title, rows[second_id].title
    explanations = _explain(job, comparison.changes, settings) if comparison.changes else {}
    return comparison_result(comparison, *titles, explanations)


jobs.HANDLERS["document_summary"] = jobs.JobHandler("ai", _run_summary)
jobs.HANDLERS["document_details"] = jobs.JobHandler("ai", _run_details)
jobs.HANDLERS["document_compare"] = jobs.JobHandler("ai", _run_compare)
