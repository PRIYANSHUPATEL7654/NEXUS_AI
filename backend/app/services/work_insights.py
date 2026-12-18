"""Plans the day, finds deadline risks and blockers, and reviews the week from the owner's tasks.

Plain code: no model is involved, so every number can be checked by hand. Work days are Monday to Friday.
"""

import math
import statistics
from dataclasses import dataclass, field
from datetime import date, timedelta

from ..models import WorkTask
from .wording import day_text


DONE = {"completed", "cancelled"}
# A delay factor needs this many finished tasks with recorded time. Fewer would be chance.
HISTORY_NEEDED = 5
SMALLEST_REMAINDER = 15


def middle(task) -> int:
    return (task.estimated_minutes_low + task.estimated_minutes_high) // 2


def remaining(task, factor: float | None = None) -> int:
    """Minutes still needed: the middle estimate, scaled by past delays, less the time already recorded."""
    planned = math.ceil(middle(task) * (factor or 1))
    return max(planned - (task.actual_minutes or 0), SMALLEST_REMAINDER)


def is_open(task) -> bool:
    return task.status not in DONE


def leaves(tasks: list[WorkTask]) -> list[WorkTask]:
    """Tasks without subtasks. A task with subtasks is only their container, so its own estimate would count twice."""
    parents = {task.parent_task_id for task in tasks if task.parent_task_id is not None}
    return [task for task in tasks if task.id not in parents]


def work_days(first: date, last: date) -> int:
    """Monday to Friday from first to last, both included."""
    if last < first:
        return 0
    days = (last - first).days + 1
    weeks, rest = divmod(days, 7)
    return weeks * 5 + sum((first + timedelta(offset)).weekday() < 5 for offset in range(rest))


def next_work_day(day: date) -> date:
    while day.weekday() >= 5:
        day += timedelta(1)
    return day


def finish_days(minutes: list[int], start: date, per_day: int) -> list[date]:
    """The work day on which each piece of work ends, done one after another at a fixed number of minutes a day."""
    day, left, ends = next_work_day(start), per_day, []
    for amount in minutes:
        while amount > left:
            amount -= left
            day, left = next_work_day(day + timedelta(1)), per_day
        left -= amount
        ends.append(day)
    return ends


def hours(minutes: int) -> str:
    whole, rest = divmod(round(minutes), 60)
    return f"{whole} h {rest} min" if whole and rest else f"{whole} h" if whole else f"{rest} min"


@dataclass
class Ranked:
    task: WorkTask
    score: int
    reasons: list[str] = field(default_factory=list)
    minutes: int = 0


class Workload:
    """All calculations over one owner's tasks on one day."""

    def __init__(self, tasks: list[WorkTask], today: date, per_day: int):
        self.today, self.per_day = today, per_day
        self.all = {task.id: task for task in tasks}
        self.work = [task for task in leaves(tasks) if is_open(task)]
        self.factor = delay_factor(tasks)

    def waiting_on(self, task) -> list[WorkTask]:
        return [self.all[number] for number in task.dependencies if number in self.all and is_open(self.all[number])]

    def needed_by(self, task) -> list[WorkTask]:
        return [other for other in self.work if task.id in other.dependencies]

    def rank(self, task) -> Ranked:
        score, reasons = task.priority * 10, [f"Priority {task.priority}"]
        if task.due_date:
            days = (task.due_date - self.today).days
            if days < 0:
                score += 100 + min(-days, 30)
                reasons.append(f"Overdue by {-days} {'day' if days == -1 else 'days'}")
            elif days <= 2:
                score += 60
                reasons.append("Due today" if days == 0 else f"Due in {days} {'day' if days == 1 else 'days'}")
            elif days <= 7:
                score += 30
                reasons.append(f"Due in {days} days")
        if task.status == "in_progress":
            score += 15
            reasons.append("Already started")
        waiting = self.needed_by(task)
        if waiting:
            score += 5 * len(waiting)
            reasons.append(f"{len(waiting)} {'task waits' if len(waiting) == 1 else 'tasks wait'} for it")
        return Ranked(task, score, reasons, remaining(task, self.factor))

    def ranked(self) -> list[Ranked]:
        ready = [task for task in self.work if task.status != "blocked" and not self.waiting_on(task)]
        return sorted((self.rank(task) for task in ready), key=lambda item: (-item.score, item.task.due_date or date.max, item.task.id))

    def today_plan(self) -> tuple[list[Ranked], int]:
        """The most urgent ready tasks that fit into today's minutes. The first one is always shown, also when it is longer."""
        chosen, used = [], 0
        for item in self.ranked():
            if chosen and used + item.minutes > self.per_day:
                continue
            chosen.append(item)
            used += item.minutes
            if used >= self.per_day:
                break
        return chosen, used

    def risks(self) -> list[dict]:
        """Earliest deadline first: a task is at risk when the work due by its date needs more time than the work days until then."""
        found, before = [], 0
        for task in sorted((task for task in self.work if task.due_date), key=lambda task: (task.due_date, task.id)):
            before += remaining(task, self.factor)
            if task.due_date < self.today:
                found.append(self._risk(task, "overdue", f"Overdue since {day_text(task.due_date)}"))
                continue
            available = work_days(self.today, task.due_date) * self.per_day
            if before > available:
                found.append(self._risk(task, "too_little_time", (
                    f"Work due by {day_text(task.due_date)} needs about {hours(before)}; "
                    f"{work_days(self.today, task.due_date)} work days at {hours(self.per_day)} give {hours(available)}"
                )))
                continue
            later = [other for other in self.waiting_on(task) if other.due_date is None or other.due_date > task.due_date]
            if later:
                found.append(self._risk(task, "waits_for_later_task", f"Waits for “{later[0].title}”, which is due later or has no date"))
            elif task.status == "blocked" and (task.due_date - self.today).days <= 7:
                found.append(self._risk(task, "blocked", "Marked blocked and due within a week"))
        return found

    def _risk(self, task, kind: str, reason: str) -> dict:
        return {"task_id": task.id, "title": task.title, "due_date": task.due_date, "kind": kind, "reason": reason}

    def blockers(self) -> list[dict]:
        """Tasks that hold other work back: marked blocked, or unfinished while others wait for them."""
        found = []
        for task in self.work:
            waiting = self.needed_by(task)
            if task.status == "blocked" or waiting:
                found.append({
                    "task_id": task.id, "title": task.title, "status": task.status, "waiting": [other.title for other in waiting],
                    "reason": "Marked blocked" if task.status == "blocked" else f"{len(waiting)} {'task waits' if len(waiting) == 1 else 'tasks wait'} for it",
                })
        return sorted(found, key=lambda item: (-len(item["waiting"]), item["status"] != "blocked", item["task_id"]))

    def week(self) -> dict:
        start = self.today - timedelta(6)
        finished = [
            task for task in leaves(list(self.all.values()))
            if task.status == "completed" and task.completed_at and start <= task.completed_at.date() <= self.today
        ]
        timed = [task for task in finished if task.actual_minutes]
        coming = [task for task in self.work if task.due_date and self.today <= task.due_date <= self.today + timedelta(6)]
        return {
            "first_day": start, "last_day": self.today, "completed": len(finished), "completed_titles": [task.title for task in finished[:10]],
            "recorded_minutes": sum(task.actual_minutes for task in timed),
            "estimated_minutes_of_timed": sum(middle(task) for task in timed),
            "overdue": sum(task.due_date < self.today for task in self.work if task.due_date),
            "due_next_7_days": len(coming), "minutes_due_next_7_days": sum(remaining(task, self.factor) for task in coming),
            "in_progress": sum(task.status == "in_progress" for task in self.work),
        }

    def load(self) -> dict:
        week_end = self.today + timedelta(6)
        due = sum(remaining(task, self.factor) for task in self.work if task.due_date and task.due_date <= week_end)
        return {
            "remaining_minutes": sum(remaining(task, self.factor) for task in self.work),
            "due_this_week_minutes": due, "capacity_this_week_minutes": work_days(self.today, week_end) * self.per_day,
            "open_tasks": len(self.work), "without_due_date": sum(task.due_date is None for task in self.work),
        }


def delay_factor(tasks: list[WorkTask]) -> float | None:
    """The middle ratio of recorded to estimated time, from at least five finished tasks. None means not enough history."""
    ratios = [
        task.actual_minutes / middle(task) for task in leaves(tasks)
        if task.status == "completed" and task.actual_minutes and middle(task) > 0
    ]
    return round(statistics.median(ratios), 2) if len(ratios) >= HISTORY_NEEDED else None


def progress(tasks: list[WorkTask]) -> dict:
    """Share of a project's work that is done, by count and by estimated minutes. Cancelled tasks are left out."""
    counted = [task for task in leaves(tasks) if task.status != "cancelled"]
    done = [task for task in counted if task.status == "completed"]
    total_minutes = sum(middle(task) for task in counted)
    return {
        "tasks": len(counted), "completed": len(done),
        "percent": round(100 * sum(middle(task) for task in done) / total_minutes) if total_minutes else 0,
    }


def creates_cycle(task_id: int, dependencies: list[int], tasks: dict[int, WorkTask]) -> bool:
    """Report whether a task would end up waiting for itself through its dependencies."""
    seen, stack = set(), list(dependencies)
    while stack:
        current = stack.pop()
        if current == task_id:
            return True
        if current in seen or current not in tasks:
            continue
        seen.add(current)
        stack.extend(tasks[current].dependencies)
    return False
