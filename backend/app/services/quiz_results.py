"""Works out scores, weak topics and the next difficulty from real answers. No AI is used.

Only the first answer to a question counts. The right answer is shown afterwards, so a
second try says little about what the learner knew.
"""

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import LearningTopic, QuizAttempt, QuizQuestion
from .quiz_generation import TOKEN


LEVELS = ("easy", "medium", "hard")
RECENT_ANSWERS = 10
ENOUGH_ANSWERS = 5
WEAK_BELOW = 60
DIFFICULTY_ANSWERS = 5
ARTICLES = {"the", "a", "an", "rs", "inr", "rupees"}


@dataclass(frozen=True)
class Answered:
    question_id: int
    topic_id: int
    is_correct: bool
    difficulty: str | None


def same_answer(given: str, right: str) -> bool:
    """Accept the same words or number, ignoring capitals, punctuation and articles."""
    def plain(text: str) -> list[str]:
        text = re.sub(r"(?<![\w-])[-−](?=\d)", "minus ", text.lower().replace(",", ""))
        return [word for word in TOKEN.findall(text) if word not in ARTICLES]
    return bool(plain(given)) and plain(given) == plain(right)


def first_answers(db: Session, user_id: int, topic_ids: Iterable[int]) -> dict[int, list[Answered]]:
    """Return the first answer to each question, oldest first, for every topic."""
    first = select(
        QuizAttempt.id, QuizAttempt.question_id, QuizAttempt.is_correct,
        QuizQuestion.topic_id, QuizQuestion.difficulty,
    ).join(QuizQuestion, QuizQuestion.id == QuizAttempt.question_id).where(
        QuizAttempt.user_id == user_id, QuizQuestion.user_id == user_id, QuizQuestion.topic_id.in_(list(topic_ids)),
    ).distinct(QuizAttempt.question_id).order_by(QuizAttempt.question_id, QuizAttempt.id).subquery()
    found: dict[int, list[Answered]] = defaultdict(list)
    # An answer that waits for its mark is left out, and a later try does not replace it.
    for row in db.execute(select(first).where(first.c.is_correct.is_not(None)).order_by(first.c.id)):
        found[row.topic_id].append(Answered(row.question_id, row.topic_id, row.is_correct, row.difficulty))
    return found


def percent(answers: list[Answered]) -> float:
    return round(100 * sum(item.is_correct for item in answers) / len(answers), 2) if answers else 0.0


def standing(answers: list[Answered]) -> str:
    """Return "weak", "good" or "too_few" for the recent answers of one topic."""
    if len(answers) < ENOUGH_ANSWERS:
        return "too_few"
    recent = answers[-RECENT_ANSWERS:]
    return "weak" if 100 * sum(item.is_correct for item in recent) < WEAK_BELOW * len(recent) else "good"


def next_difficulty(answers: list[Answered]) -> str:
    """Go one step up after four right of the last five at a level, and down after two or fewer."""
    current = next((item.difficulty for item in reversed(answers) if item.difficulty), "medium")
    recent = [item for item in answers if item.difficulty == current][-DIFFICULTY_ANSWERS:]
    place = LEVELS.index(current)
    if len(recent) == DIFFICULTY_ANSWERS:
        right = sum(item.is_correct for item in recent)
        place += 1 if right >= 4 else -1 if right <= 2 else 0
    return LEVELS[max(0, min(place, len(LEVELS) - 1))]


def weak_topic_ids(db: Session, user_id: int, topic_ids: Iterable[int]) -> set[int]:
    return {topic_id for topic_id, answers in first_answers(db, user_id, topic_ids).items() if standing(answers) == "weak"}


def _to_read(db: Session, user_id: int, topic_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    """Return the places behind questions whose latest answer was wrong."""
    latest = select(QuizAttempt.question_id, QuizAttempt.is_correct).where(
        QuizAttempt.user_id == user_id, QuizAttempt.is_correct.is_not(None),
    ).distinct(QuizAttempt.question_id).order_by(
        QuizAttempt.question_id, QuizAttempt.id.desc(),
    ).subquery()
    rows = db.scalars(select(QuizQuestion).join(latest, latest.c.question_id == QuizQuestion.id).where(
        QuizQuestion.user_id == user_id, QuizQuestion.topic_id.in_(topic_ids), latest.c.is_correct.is_(False),
        QuizQuestion.quote.is_not(None), QuizQuestion.source_document_id.is_not(None),
    ).order_by(QuizQuestion.id))
    places: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        places[row.topic_id].append({
            "question_id": row.id, "document_id": row.source_document_id, "quote": row.quote,
            "page_number": row.page_number, "section": row.section,
        })
    return places


def topic_results(db: Session, user_id: int, topics: list[LearningTopic]) -> list[dict[str, Any]]:
    ids = [topic.id for topic in topics]
    answers = first_answers(db, user_id, ids)
    places = _to_read(db, user_id, ids)
    order = {"weak": 0, "good": 1, "too_few": 2}
    results = []
    for topic in topics:
        mine = answers.get(topic.id, [])
        results.append({
            "topic_id": topic.id, "topic_title": topic.title, "answered": len(mine), "correct": sum(item.is_correct for item in mine),
            "score_percent": percent(mine), "recent_percent": percent(mine[-RECENT_ANSWERS:]), "standing": standing(mine),
            "next_difficulty": next_difficulty(mine), "to_read": places.get(topic.id, []), "document_id": topic.source_document_id,
        })
    return sorted(results, key=lambda item: (order[item["standing"]], item["recent_percent"]))


def weekly_answers(db: Session, user_id: int, topic_ids: list[int], timezone: str) -> dict[Any, tuple[int, int]]:
    """Return how many first answers were given and right in each week, by its Monday."""
    local = func.timezone(timezone, QuizAttempt.attempted_at)
    first = select(QuizAttempt.question_id, QuizAttempt.is_correct, func.date_trunc("week", local).label("week")).join(
        QuizQuestion, QuizQuestion.id == QuizAttempt.question_id,
    ).where(
        QuizAttempt.user_id == user_id, QuizQuestion.topic_id.in_(topic_ids),
    ).distinct(QuizAttempt.question_id).order_by(QuizAttempt.question_id, QuizAttempt.id).subquery()
    rows = db.execute(select(first.c.week, func.count(), func.count().filter(first.c.is_correct)).where(
        first.c.is_correct.is_not(None),
    ).group_by(first.c.week))
    return {week.date(): (answered, right) for week, answered, right in rows}
