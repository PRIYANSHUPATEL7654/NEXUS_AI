"""Turns an ordered list of topics into a calendar. Plain date arithmetic; no AI is used.

Every study day adds up to the minutes the learner chose. Quizzes and short revisions
take at most half of a day, and the rest goes to the topic of that day.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta


REVISION_GAPS = (1, 3, 7, 14)
# A revision that cannot happen close to its day is left out.
REVISION_SLACK = 3
LONGEST_PLAN = 366
SHORTEST_STUDY = 10
# A week with fewer study days has no day to spare for a checkpoint.
CHECKPOINT_WEEK = 3
TITLES = {"study": "Learn", "practice": "Practise", "quiz": "Quiz", "revision": "Revise", "checkpoint": "Checkpoint"}


class ScheduleError(ValueError):
    pass


@dataclass(frozen=True)
class Slot:
    day: date
    kind: str
    minutes: int
    topic: int | None
    title: str


def study_days(start: date, end: date, weekdays: list[int]) -> list[date]:
    return [day for step in range(min((end - start).days + 1, LONGEST_PLAN)) if (day := start + timedelta(step)).weekday() in weekdays]


def _checkpoints(days: list[date], start: date) -> set[date]:
    weeks: dict[int, list[date]] = defaultdict(list)
    for day in days:
        weeks[(day - start).days // 7].append(day)
    return {week[-1] for week in weeks.values() if len(week) >= CHECKPOINT_WEEK}


def build_schedule(
    topics: list[str], start: date, end: date, weekdays: list[int], minutes: int,
    revise_first: list[str] | None = None, studied: dict[int, date] | None = None,
) -> list[Slot]:
    """Return the sessions of a plan in order.

    Topics are named by their place: first those in revise_first, then topics, then the
    ones in studied, which maps a place to the day the topic was last studied.
    """
    weak = revise_first or []
    names = [*weak, *topics]
    days = study_days(start, end, weekdays)
    checkpoints = _checkpoints(days, start)
    main = [day for day in days if day not in checkpoints]
    if names and not main:
        raise ScheduleError("There is no study day in this time. Choose a later end or more days of the week.")

    small = max(5, minutes // 6)
    on_day: dict[date, list[int]] = defaultdict(list)
    quiz_on: dict[date, int] = {}
    last_day: dict[int, date] = {}
    for place in range(len(names)):
        first, after = place * len(main) // len(names), (place + 1) * len(main) // len(names)
        block = main[first:max(after, first + 1)]
        for day in block:
            on_day[day].append(place)
        last_day[place] = block[-1]
        # Several topics can share a day. One quiz then covers the last of them.
        quiz_on[block[-1]] = place
    most = max((len(places) for places in on_day.values()), default=1)
    if (minutes - small) // most < SHORTEST_STUDY:
        raise ScheduleError("There are too many topics for this time. Choose fewer topics, more days or more minutes.")

    revisions: dict[date, list[int]] = defaultdict(list)
    due = [(finished + timedelta(gap), place) for place, finished in [*last_day.items(), *(studied or {}).items()] for gap in REVISION_GAPS]
    for target, place in sorted(due):
        if target < start:
            continue
        for day in days:
            if not target <= day <= target + timedelta(REVISION_SLACK):
                continue
            extras = len(revisions[day]) + (day in quiz_on) + 1
            left = (minutes - extras * small) // max(1, len(on_day[day]))
            if place not in revisions[day] and 2 * extras * small <= minutes and left >= SHORTEST_STUDY:
                revisions[day].append(place)
                break

    return _slots(days, checkpoints, names, len(weak), on_day, quiz_on, revisions, minutes, small)


def _slots(days, checkpoints, names, weak, on_day, quiz_on, revisions, minutes, small) -> list[Slot]:
    slots: list[Slot] = []
    begun: set[int] = set()
    week: list[str] = []
    for day in days:
        def add(kind: str, spent: int, place: int | None, about: str) -> None:
            slots.append(Slot(day, kind, spent, place, f"{TITLES[kind]}: {about}"[:300]))

        for place in revisions[day]:
            # Topics studied before this plan have no name here. The caller knows them.
            add("revision", small, place, names[place] if place < len(names) else "")
        left = minutes - small * (len(revisions[day]) + (day in quiz_on))
        for number, place in enumerate(on_day[day]):
            share = left // len(on_day[day]) + (left % len(on_day[day]) if number == 0 else 0)
            add("revision" if place < weak else "practice" if place in begun else "study", share, place, names[place])
            begun.add(place)
            if names[place] not in week:
                week.append(names[place])
        if day in quiz_on:
            add("quiz", small, quiz_on[day], names[quiz_on[day]])
        if day in checkpoints:
            add("checkpoint", left, None, ", ".join(week) or "what you learned so far")
            week = []
    return slots
