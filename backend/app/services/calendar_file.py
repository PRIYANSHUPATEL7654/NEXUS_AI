"""The owner's dates as an iCalendar (.ics) file that Google, Outlook or Apple Calendar can import.

Only titles and dates go into the file: no amounts, notes or document text, because the owner may import it into an
outside calendar. Every event is an all-day event with a fixed UID, so importing a newer file updates the same events.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import DocumentDetail, KnowledgeDocument, LearningGoal, SavingsGoal, StudySession, User, WorkProject, WorkTask
from .user_time import user_today


PAST_DAYS = 30
MAX_EVENTS = 500
DOMAIN = "nexus-ai.local"
CLOSED = ("completed", "cancelled")


@dataclass(frozen=True)
class Event:
    uid: str
    day: date
    title: str
    category: str


def escape(text: str) -> str:
    """Text as iCalendar wants it: backslash, semicolon, comma and line breaks escaped."""
    text = text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return text.replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")


def fold(line: str) -> str:
    """Split a line into pieces of at most 75 bytes, never inside a character, each later piece starting with a space."""
    pieces, current, size = [], "", 0
    for character in line:
        width = len(character.encode("utf-8"))
        limit = 75 if not pieces else 74
        if size + width > limit:
            pieces.append(current)
            current, size = "", 0
        current += character
        size += width
    pieces.append(current)
    return "\r\n ".join(pieces)


def events(db: Session, user: User) -> list[Event]:
    today = user_today(user)
    start = today - timedelta(days=PAST_DAYS)
    found: list[Event] = []
    projects = {project.id: project for project in db.scalars(select(WorkProject).where(WorkProject.user_id == user.id))}
    for project in projects.values():
        if project.due_date and project.due_date >= start and project.status not in CLOSED:
            found.append(Event(f"project-{project.id}", project.due_date, f"Project due: {project.title}", "Work"))
    for task in db.scalars(select(WorkTask).where(
        WorkTask.user_id == user.id, WorkTask.due_date >= start, WorkTask.status.not_in(CLOSED),
    )):
        project = projects.get(task.project_id)
        where = f" ({project.title})" if project else ""
        found.append(Event(f"task-{task.id}", task.due_date, f"Task due: {task.title}{where}", "Work"))
    for goal in db.scalars(select(LearningGoal).where(
        LearningGoal.user_id == user.id, LearningGoal.target_date >= start, LearningGoal.status == "active",
    )):
        found.append(Event(f"learning-goal-{goal.id}", goal.target_date, f"Learning goal: {goal.title}", "Learn"))
    for session in db.scalars(select(StudySession).where(
        StudySession.user_id == user.id, StudySession.day >= today, StudySession.status == "planned",
    )):
        found.append(Event(f"study-{session.id}", session.day, f"Study ({session.kind}, {session.minutes} min): {session.title}", "Learn"))
    for goal in db.scalars(select(SavingsGoal).where(SavingsGoal.user_id == user.id, SavingsGoal.target_date >= start)):
        if goal.saved_amount < goal.target_amount:
            found.append(Event(f"savings-goal-{goal.id}", goal.target_date, f"Savings goal date: {goal.name}", "Money"))
    for detail, title in db.execute(select(DocumentDetail, KnowledgeDocument.title).join(
        KnowledgeDocument, KnowledgeDocument.id == DocumentDetail.document_id,
    ).where(
        DocumentDetail.user_id == user.id, DocumentDetail.kind == "deadline", DocumentDetail.status == "accepted",
        DocumentDetail.due_date >= start,
    )):
        what = detail.about or detail.value
        found.append(Event(f"deadline-{detail.id}", detail.due_date, f"Deadline: {what} ({title})", "Documents"))
    found.sort(key=lambda event: (event.day, event.title))
    return found[:MAX_EVENTS]


def build(db: Session, user: User, now: datetime | None = None) -> str:
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//NEXUS AI//Calendar export//EN", "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH", "X-WR-CALNAME:NEXUS",
    ]
    for event in events(db, user):
        lines += [
            "BEGIN:VEVENT",
            f"UID:{event.uid}-{user.id}@{DOMAIN}",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{event.day:%Y%m%d}",
            f"DTEND;VALUE=DATE:{event.day + timedelta(days=1):%Y%m%d}",
            f"SUMMARY:{escape(event.title[:250])}",
            f"CATEGORIES:{escape(event.category)}",
            "TRANSP:TRANSPARENT",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "".join(fold(line) + "\r\n" for line in lines)
