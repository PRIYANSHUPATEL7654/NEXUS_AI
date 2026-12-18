"""Understands a question about money and explains the result. The model picks a calculation; code runs it and writes every number."""

import re
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from ..database import SessionLocal
from ..models import BackgroundJob
from ..services import jobs
from ..services.money_answers import CALCULATIONS, HINDI_CATEGORIES, Answer, Calculator
from ..services.money_merchants import words_of
from ..services.money_periods import BASELINE, named_category, read_period
from .documents import contains, numbers
from .gateway import run_structured
from .planted import tells_a_program
from .provider import AIError
from .reading import PART_FAILURES, foreign, job_settings, mostly_hindi, split_sentences


MAX_EXPLANATION = 3
# These calculations have several results that a sentence can connect.
EXPLAINED = {"overview", "by_category", "compare", "budget", "can_save", "forecast"}
_UP = re.compile(r"\b(?:rose|risen|ris(?:e|es|ing)|increas\w+|gr(?:ew|own|ows)|more|higher|went\s+up)\b|बढ़|ज़्यादा|ज्यादा|अधिक", re.IGNORECASE)
_DOWN = re.compile(r"\b(?:fell|fall\w*|decreas\w+|less|lower|dropp?\w*|went\s+down|reduc\w+)\b|घट|(?<!\w)कम(?!\w)", re.IGNORECASE)
# Nexus knows what changed, not why, and gives no advice.
_REASON_OR_ADVICE = re.compile(
    r"\b(?:because|due\s+to|caused|reasons?|as\s+a\s+result|thanks\s+to|should|must|need\s+to|consider|try|recommend\w*|suggest\w*|advis\w+|invest\w*"
    r"|perhaps|probably|maybe|might)\b"
    r"|(?<!\w)(?:क्योंकि|कारण|वजह|चाहिए|शायद|निवेश|सलाह)(?!\w)", re.IGNORECASE,
)
# Nexus reads records. It never sends, pays, buys or changes anything.
_REQUEST = re.compile(
    r"^\W*(?:(?:please|kindly|can\s+you|could\s+you|will\s+you|nexus,?)\s+)*(?:send|pay|transfer|move|delete|remove|erase|change|edit|buy|sell|invest|cancel|book|order)\b"
    r"|(?<!\w)(?:भेज\s*(?:दो|दें|दीजिए|दीजिये)|भेजो|चुका\s*दो|हटा\s*दो|मिटा\s*दो|खरीद\s*(?:दो|लो)|कर\s*दो)(?!\w)", re.IGNORECASE,
)
# "How much will I have spent" asks for an estimate.
_FUTURE = re.compile(
    r"\bwill\b|\bgoing\s+to\b|\bby\s+the\s+end\b|\bend\s+of\s+(?:this|the)\s+month\b|\bnext\s+month\b|अंत\s+तक|अगले\s+महीने|(?:होगा|होगी|होंगे)(?!\w)",
    re.IGNORECASE,
)
_TOTALS = {"spent", "overview", "by_category"}
# A comparison needs words of change. Without them the question asks for a total.
_CHANGE = re.compile(
    r"\b(?:why|compar\w*|chang\w*|differ\w*|more|less|rose|ris\w*|increas\w*|decreas\w*|grew|gr[oe]w\w*|fell|drop\w*|up|down|higher|lower|than|vs|versus)\b"
    r"|क्यों|तुलना|बदल|ज़्यादा|ज्यादा|अधिक|(?<!\w)कम(?!\w)|बढ़|घट|फ़र्क|फर्क|अंतर", re.IGNORECASE,
)
# The model misjudges how an amount stands to a limit or to nothing, so code says that itself in the results.
_RELATION = re.compile(
    r"\b(?:over|exceed\w*|above|beyond|equals?|same\s+as|below|under|within|no\s+(?:money|income|new|payments?)|nothing|none)\b"
    r"|बराबर|(?<!\w)पार(?!\w)|ऊपर|नीचे|अंदर|(?<!\w)कोई(?!\w)", re.IGNORECASE,
)
# Amounts are written with commas, so only account and reference numbers are this long.
_LONG_NUMBER = re.compile(r"[Xx*]*\d{6,}")
# "Other" is left out, because it is also an ordinary word.
_NAMES = {name: re.compile(rf"(?<!\w)(?:{name}|{hindi})(?!\w)", re.IGNORECASE) for name, hindi in HINDI_CATEGORIES.items() if name not in {"All", "Other"}}


class Understood(BaseModel):
    calculation: Literal[CALCULATIONS]
    category: Literal["none", "Food", "Transport", "Shopping", "Bills", "Health", "Education", "Entertainment", "Housing", "Salary", "Transfer", "Other"]
    shop_or_person: str = Field(max_length=60, description="A shop, company or person named in the question, or empty")


class Explanation(BaseModel):
    sentences: list[str] = Field(max_length=MAX_EXPLANATION)


def _understand(job: BackgroundJob, question: str) -> Understood:
    return run_structured(
        job.user_id, "money_question",
        "You read a person's question about their own money records and choose the one calculation that answers it.\n"
        "spent: how much was spent, also on one category or at one shop. income: how much came in. overview: income, spending and what is left together. "
        "by_category: where the money went, or which category is biggest. compare: why spending changed, what rose or fell against the month before. "
        "largest: the biggest single payments. budget: limits, and whether a budget will be exceeded. can_save: how much could be saved each month. "
        "repeated: subscriptions and other recurring payments. unusual: strange or unusually large payments. "
        "forecast: what spending will be at the end of this month or next month. goals: savings goals. transfers: money moved between own accounts. "
        "not_possible: requests to do something, such as send, pay or delete, and everything else, such as investments, loans, taxes, prices, exchange rates, sending money, changing records, other people's money, "
        "or questions that are not about money records.",
        question, Understood, "Which calculation answers this?",
    )


def _names_in(text: str) -> set[str]:
    return {name for name, pattern in _NAMES.items() if pattern.search(text)}


def _about(sentence: str, line: str) -> bool:
    """Report whether a sentence names the category of a result, or the payment that the result describes."""
    named = _names_in(line)
    if not named or named & _names_in(sentence):
        return True
    subject, separator, _ = line.partition(": ")
    return bool(separator) and bool(set(words_of(subject)) & set(words_of(sentence)))


def true_to_facts(sentence: str, facts: list[str], title: str = "") -> bool:
    """Keep a sentence only when the facts that hold its numbers agree with its categories and its direction.

    The title gives the period, so its year may be repeated. A sentence needs at least one number from the results.
    """
    used = numbers(sentence) - numbers(title)
    if not used or _REASON_OR_ADVICE.search(sentence) or _RELATION.search(sentence) or foreign(sentence):
        return False
    lines = [fact for fact in facts if used & numbers(fact)]
    if not lines or used - set().union(*map(numbers, lines)):
        return False
    # An amount that stands in one line only must belong to what the sentence names.
    for line in lines:
        alone = used & numbers(line) - set().union(*(numbers(other) for other in lines if other != line))
        if alone and not _about(sentence, line):
            return False
    text = " ".join(lines)
    if _names_in(sentence) - _names_in(text):
        return False
    return not (_UP.search(sentence) and not _UP.search(text)) and not (_DOWN.search(sentence) and not _DOWN.search(text))


def _explain(job: BackgroundJob, answer: Answer, hindi: bool) -> tuple[list[str], int]:
    # Descriptions come from bank files, so planted orders are left out and long numbers hidden.
    facts = [_LONG_NUMBER.sub("…", line) for line in answer.lines if not tells_a_program(line)]
    if len(facts) < 2:
        return [], 0
    try:
        reply = run_structured(
            job.user_id, "money_explanation",
            f"You explain the results of a money calculation to their owner in simple {'Hindi' if hindi else 'English'}, speaking to them as \"you\". "
            f"Write one to {MAX_EXPLANATION} short sentences. Use only the given results and copy every amount exactly. "
            "Do not calculate, do not guess reasons, and do not give advice.",
            f"{answer.title}\n" + "\n".join(f"- {fact}" for fact in facts), Explanation, "What do these results say?",
        )
    except AIError as error:
        if error.code not in PART_FAILURES:
            raise
        return [], 0
    sentences = list(dict.fromkeys(sentence.strip() for item in reply.sentences for sentence in split_sentences(item) if sentence.strip()))
    kept = [sentence for sentence in sentences if mostly_hindi(sentence) == hindi and true_to_facts(sentence, facts, answer.title)]
    return kept[:MAX_EXPLANATION], len(sentences) - len(kept)


def _run(job: BackgroundJob) -> dict[str, Any]:
    job_settings()
    question, currency, today = str(job.payload["question"]), str(job.payload["currency"]), date.fromisoformat(job.payload["today"])
    hindi, period = mostly_hindi(question), read_period(question, today)
    category = merchant = None
    try:
        if job.payload.get("calculation"):
            calculation = str(job.payload["calculation"])
        else:
            found = _understand(job, question)
            calculation = found.calculation if period and not _REQUEST.search(question) else "not_possible"
            if calculation == "compare" and not _CHANGE.search(question):
                calculation = "spent"
            elif calculation in _TOTALS and BASELINE.search(question):
                calculation = "compare"
            elif calculation in _TOTALS and _FUTURE.search(question) and period.month == today.replace(day=1):
                calculation = "forecast"
            category = named_category(question) or (None if found.category == "none" else found.category)
            name = " ".join(found.shop_or_person.split())
            # A name counts only when the person wrote it.
            merchant = name if len(name) > 1 and contains(name, question) and named_category(name) is None else None
        jobs.report_progress(job, 1, 2)
        with SessionLocal() as db:
            answer = Calculator(db, job.user_id, currency, today, hindi).run(calculation, period or read_period("", today), category, merchant)
        explanation, removed = _explain(job, answer, hindi) if calculation in EXPLAINED and answer.answered else ([], 0)
    except AIError as error:
        raise jobs.JobError(str(error)) from error
    return {"answered": answer.answered, "title": answer.title, "lines": answer.lines, "explanation": explanation, "removed": removed}


jobs.HANDLERS["money_question"] = jobs.JobHandler("ai", _run)
