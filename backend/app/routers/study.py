"""Study plans, the conversation with the tutor, and the AI requests of Learn."""

import hashlib
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..ai import gateway, quizzes, study_plans, tutor  # noqa: F401  Registers the AI job handlers.
from ..database import get_db
from ..learn_schemas import Difficulty, QuestionKind
from ..models import LearningTopic, QuizAttempt, StudyPlan, StudySession, TutorMessage, User
from ..security import get_current_active_user
from ..services.quiz_results import weak_topic_ids
from ..services.study_schedule import LONGEST_PLAN, TITLES, ScheduleError, Slot, build_schedule
from ..services.user_time import user_today
from .ai import AIJobResponse
from .learn import owned_goal, owned_question, owned_topic, status_for, validate_owned_document


router = APIRouter(tags=["Learn"])
MAX_PLAN_TOPICS = 40


class QuizRequest(BaseModel):
    question_count: int = Field(default=5, ge=1, le=10)
    difficulty: Difficulty = "medium"
    kinds: list[QuestionKind] = Field(default=["multiple_choice"], min_length=1, max_length=5)

    @field_validator("kinds")
    @classmethod
    def once_each(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(value))


class TutorRequest(BaseModel):
    action: Literal["explain_simple", "explain_technical", "example", "exercise", "explain_mistake", "ask"]
    message: str | None = Field(default=None, max_length=1000)
    question_id: int | None = None

    @model_validator(mode="after")
    def complete(self):
        self.message = " ".join((self.message or "").split()) or None
        if self.action == "ask" and (self.message is None or len(self.message) < 3):
            raise ValueError("Write a question")
        if self.action == "explain_mistake" and self.question_id is None:
            raise ValueError("Choose a quiz question")
        return self


class TutorMessageResponse(BaseModel):
    id: int
    topic_id: int
    role: Literal["learner", "tutor"]
    content: str
    details: dict[str, Any] | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PlanSuggestionRequest(BaseModel):
    request: str = Field(min_length=3, max_length=300)
    days: int = Field(ge=1, le=LONGEST_PLAN)

    @field_validator("request")
    @classmethod
    def tidy(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < 3:
            raise ValueError("Describe what you want to learn")
        return cleaned


class PlanTopic(BaseModel):
    topic_id: int | None = None
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    document_id: int | None = None

    @model_validator(mode="after")
    def named(self):
        if self.title is not None:
            self.title = " ".join(self.title.split())
        if self.topic_id is None and len(self.title or "") < 2:
            raise ValueError("Give every topic a name")
        return self


class PlanRequest(BaseModel):
    topics: list[PlanTopic] = Field(min_length=1, max_length=MAX_PLAN_TOPICS)
    start_date: date
    days: int = Field(ge=1, le=LONGEST_PLAN)
    weekdays: list[int] = Field(min_length=1, max_length=7)
    minutes_per_day: int = Field(ge=15, le=600)

    @field_validator("weekdays")
    @classmethod
    def real_days(cls, value: list[int]) -> list[int]:
        if any(not 0 <= day <= 6 for day in value):
            raise ValueError("Choose days from Monday (0) to Sunday (6)")
        return sorted(set(value))


class PlannedSession(BaseModel):
    day: date
    kind: str
    title: str
    minutes: int


class SessionResponse(PlannedSession):
    id: int
    topic_id: int | None
    status: Literal["planned", "done", "skipped"]
    completed_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class PlanResponse(BaseModel):
    id: int
    goal_id: int
    start_date: date
    end_date: date
    minutes_per_day: int
    weekdays: list[int]
    today: date
    sessions: list[SessionResponse]


class SessionUpdate(BaseModel):
    status: Literal["planned", "done", "skipped"]


class ChangeResponse(BaseModel):
    """A suggested new calendar. signature makes sure that what is accepted is what was shown."""

    needed: bool
    reasons: list[str]
    end_date: date
    problem: str | None
    signature: str | None
    sessions: list[PlannedSession]


class ChangeAccept(BaseModel):
    signature: str = Field(max_length=64)
    end_date: date | None = None


# AI requests. Each one answers with a job that the browser follows.


@router.post("/ai/topics/{topic_id}/quiz", response_model=AIJobResponse, status_code=status.HTTP_202_ACCEPTED)
def write_quiz(
    topic_id: int, payload: QuizRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    topic = owned_topic(topic_id, current_user.id, db)
    if topic.source_document_id is None:
        raise HTTPException(status_code=409, detail="Link one of your documents to this topic first. Quizzes use only your documents")
    return gateway.submit(db, current_user, "topic_quiz", {
        "topic_id": topic.id, "document_id": topic.source_document_id, "count": payload.question_count,
        "difficulty": payload.difficulty, "kinds": payload.kinds,
    }, f"quiz:{topic.id}")


@router.post("/ai/topics/{topic_id}/tutor", response_model=AIJobResponse, status_code=status.HTTP_202_ACCEPTED)
def ask_tutor(
    topic_id: int, payload: TutorRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    topic = owned_topic(topic_id, current_user.id, db)
    if payload.action == "explain_mistake":
        question = owned_question(payload.question_id, current_user.id, db)
        answered = db.scalar(select(QuizAttempt.id).where(QuizAttempt.question_id == question.id).limit(1))
        if question.topic_id != topic.id or answered is None:
            raise HTTPException(status_code=409, detail="Answer this question first")
    # One reply at a time keeps the conversation in order.
    return gateway.submit(db, current_user, "tutor", {"topic_id": topic.id, **payload.model_dump()}, f"tutor:{topic.id}")


@router.post("/ai/goals/{goal_id}/plan", response_model=AIJobResponse, status_code=status.HTTP_202_ACCEPTED)
def suggest_plan(
    goal_id: int, payload: PlanSuggestionRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    goal = owned_goal(goal_id, current_user.id, db)
    return gateway.submit(db, current_user, "study_plan", {"goal_id": goal.id, **payload.model_dump()}, f"plan:{goal.id}")


# The conversation


@router.get("/learn/topics/{topic_id}/messages", response_model=list[TutorMessageResponse])
def list_messages(
    topic_id: int, limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    owned_topic(topic_id, current_user.id, db)
    latest = db.scalars(select(TutorMessage).where(
        TutorMessage.topic_id == topic_id, TutorMessage.user_id == current_user.id,
    ).order_by(TutorMessage.id.desc()).limit(limit)).all()
    return list(reversed(latest))


@router.delete("/learn/topics/{topic_id}/messages", status_code=status.HTTP_204_NO_CONTENT)
def delete_messages(topic_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    owned_topic(topic_id, current_user.id, db)
    db.execute(delete(TutorMessage).where(TutorMessage.topic_id == topic_id, TutorMessage.user_id == current_user.id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# Study plans


def owned_plan(goal_id: int, user_id: int, db: Session, lock: bool = False) -> StudyPlan:
    statement = select(StudyPlan).where(StudyPlan.goal_id == goal_id, StudyPlan.user_id == user_id)
    plan = db.scalar(statement.with_for_update() if lock else statement)
    if plan is None:
        raise HTTPException(status_code=404, detail="This goal has no study plan")
    return plan


def plan_sessions(plan: StudyPlan, db: Session) -> list[StudySession]:
    return list(db.scalars(select(StudySession).where(
        StudySession.plan_id == plan.id,
    ).order_by(StudySession.day, StudySession.position, StudySession.id)).all())


def plan_response(plan: StudyPlan, user: User, db: Session) -> PlanResponse:
    return PlanResponse(
        id=plan.id, goal_id=plan.goal_id, start_date=plan.start_date, end_date=plan.end_date, minutes_per_day=plan.minutes_per_day,
        weekdays=plan.weekdays, today=user_today(user),
        sessions=[SessionResponse.model_validate(item) for item in plan_sessions(plan, db)],
    )


def planned(slots: list[Slot]) -> list[PlannedSession]:
    return [PlannedSession(day=slot.day, kind=slot.kind, title=slot.title, minutes=slot.minutes) for slot in slots]


def _title_key(title: str) -> str:
    return " ".join(title.lower().split())


def requested_topics(goal_id: int, payload: PlanRequest, user: User, db: Session) -> list[LearningTopic]:
    """Return the topics of a plan in order. New ones are only prepared, not saved."""
    existing = {_title_key(topic.title): topic for topic in db.scalars(select(LearningTopic).where(
        LearningTopic.goal_id == goal_id, LearningTopic.user_id == user.id,
    ))}
    topics: list[LearningTopic] = []
    for item in payload.topics:
        if item.topic_id is not None:
            topic = owned_topic(item.topic_id, user.id, db)
            if topic.goal_id != goal_id:
                raise HTTPException(status_code=422, detail="Choose topics of this goal")
        elif (topic := existing.get(_title_key(item.title))) is None:
            validate_owned_document(item.document_id, user.id, db)
            topic = LearningTopic(
                user_id=user.id, goal_id=goal_id, title=item.title, description=item.description,
                source_document_id=item.document_id, current_level=0, target_level=80, status=status_for(0, 80),
            )
        if any(_title_key(topic.title) == _title_key(other.title) for other in topics):
            raise HTTPException(status_code=422, detail=f"The topic “{topic.title}” is in the list twice")
        topics.append(topic)
    return topics


def schedule_for(topics: list[LearningTopic], payload: PlanRequest, user: User) -> list[Slot]:
    if payload.start_date < user_today(user):
        raise HTTPException(status_code=422, detail="Choose today or a later day to start")
    try:
        return build_schedule(
            [topic.title for topic in topics], payload.start_date, payload.start_date + timedelta(payload.days - 1),
            payload.weekdays, payload.minutes_per_day,
        )
    except ScheduleError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


def add_sessions(plan: StudyPlan, slots: list[Slot], topic_ids: list[int], db: Session) -> None:
    db.add_all(StudySession(
        user_id=plan.user_id, plan_id=plan.id, topic_id=None if slot.topic is None else topic_ids[slot.topic],
        day=slot.day, position=position, kind=slot.kind, title=slot.title, minutes=slot.minutes,
    ) for position, slot in enumerate(slots))


@router.get("/learn/goals/{goal_id}/plan", response_model=PlanResponse)
def read_plan(goal_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    owned_goal(goal_id, current_user.id, db)
    return plan_response(owned_plan(goal_id, current_user.id, db), current_user, db)


@router.post("/learn/goals/{goal_id}/plan/preview", response_model=list[PlannedSession])
def preview_plan(
    goal_id: int, payload: PlanRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    """Show the calendar without saving anything."""
    owned_goal(goal_id, current_user.id, db)
    with db.no_autoflush:
        return planned(schedule_for(requested_topics(goal_id, payload, current_user, db), payload, current_user))


@router.post("/learn/goals/{goal_id}/plan", response_model=PlanResponse, status_code=status.HTTP_201_CREATED)
def accept_plan(
    goal_id: int, payload: PlanRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    owned_goal(goal_id, current_user.id, db)
    topics = requested_topics(goal_id, payload, current_user, db)
    slots = schedule_for(topics, payload, current_user)
    plan = StudyPlan(
        user_id=current_user.id, goal_id=goal_id, start_date=payload.start_date,
        end_date=payload.start_date + timedelta(payload.days - 1), minutes_per_day=payload.minutes_per_day, weekdays=payload.weekdays,
    )
    db.add_all([plan, *topics])
    try:
        db.flush()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail="This goal already has a study plan. Delete it to start a new one") from error
    add_sessions(plan, slots, [topic.id for topic in topics], db)
    db.commit()
    return plan_response(plan, current_user, db)


@router.delete("/learn/goals/{goal_id}/plan", status_code=status.HTTP_204_NO_CONTENT)
def delete_plan(goal_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    """Remove the calendar. Topics, progress and quiz results stay."""
    db.delete(owned_plan(goal_id, current_user.id, db))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/learn/sessions/{session_id}", response_model=SessionResponse)
def update_session(
    session_id: int, payload: SessionUpdate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    session = db.scalar(select(StudySession).where(
        StudySession.id == session_id, StudySession.user_id == current_user.id,
    ).with_for_update())
    if session is None:
        raise HTTPException(status_code=404, detail="Study session not found")
    if session.status != payload.status:
        session.status = payload.status
        session.completed_at = datetime.now(timezone.utc) if payload.status == "done" else None
    db.commit()
    return session


def work_out_change(plan: StudyPlan, user: User, db: Session, end_date: date | None) -> tuple[ChangeResponse, list[Slot], list[int]]:
    """Fit what is left into the remaining days, and bring weak topics back."""
    today = user_today(user)
    sessions = plan_sessions(plan, db)
    missed = [item for item in sessions if item.status == "planned" and item.day < today]
    coming = {item.topic_id for item in sessions if item.status == "planned" and item.day >= today}
    ids = list(dict.fromkeys(item.topic_id for item in sessions if item.topic_id is not None))
    names = dict(db.execute(select(LearningTopic.id, LearningTopic.title).where(LearningTopic.id.in_(ids))).tuples().all())
    unfinished = list(dict.fromkeys(
        item.topic_id for item in sessions if item.status == "planned" and item.kind in {"study", "practice"}
    ))
    weak = weak_topic_ids(db, user.id, ids)
    # A weak topic that still comes back in the plan needs no change.
    revise = [topic_id for topic_id in ids if topic_id in weak and topic_id not in coming and topic_id not in unfinished]
    reasons = []
    if missed:
        reasons.append(f"{len(missed)} {'session was' if len(missed) == 1 else 'sessions were'} missed.")
    reasons += [f"Your quiz answers show that “{names[topic_id]}” needs more work." for topic_id in revise]
    end = end_date or max(plan.end_date, today)
    change = ChangeResponse(needed=bool(reasons), reasons=reasons, end_date=end, problem=None, signature=None, sessions=[])
    if not reasons:
        return change, [], []

    last_studied: dict[int, date] = {}
    for item in sessions:
        if item.status == "done" and item.kind in {"study", "practice"}:
            last_studied[item.topic_id] = item.day
    finished = [topic_id for topic_id in last_studied if topic_id not in unfinished and topic_id not in revise]
    # A day on which something was already finished stays as it is.
    start = today + timedelta(1) if any(item.status == "done" and item.day == today for item in sessions) else today
    order = [*revise, *unfinished, *finished]
    try:
        if end < start or (end - start).days >= LONGEST_PLAN:
            raise ScheduleError("Choose a later end date, at most a year from now.")
        slots = build_schedule(
            [names[topic_id] for topic_id in unfinished], start, end, plan.weekdays, plan.minutes_per_day,
            [names[topic_id] for topic_id in revise],
            {len(revise) + len(unfinished) + place: last_studied[topic_id] for place, topic_id in enumerate(finished)},
        )
    except ScheduleError as error:
        change.problem = str(error)
        return change, [], []
    slots = [
        Slot(slot.day, slot.kind, slot.minutes, slot.topic, f"{TITLES[slot.kind]}: {names[order[slot.topic]]}"[:300]) if slot.topic is not None else slot
        for slot in slots
    ]
    change.sessions = planned(slots)
    change.signature = hashlib.sha256(repr(([item.id for item in missed], slots)).encode()).hexdigest()
    return change, slots, order


@router.get("/learn/goals/{goal_id}/plan/change", response_model=ChangeResponse)
def suggest_change(
    goal_id: int, end_date: date | None = None, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    """Say whether missed sessions or weak topics call for a new calendar. Nothing is changed."""
    return work_out_change(owned_plan(goal_id, current_user.id, db), current_user, db, end_date)[0]


@router.post("/learn/goals/{goal_id}/plan/change", response_model=PlanResponse)
def accept_change(
    goal_id: int, payload: ChangeAccept, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    plan = owned_plan(goal_id, current_user.id, db, lock=True)
    change, slots, order = work_out_change(plan, current_user, db, payload.end_date)
    if change.signature is None or change.signature != payload.signature:
        raise HTTPException(status_code=409, detail="Something changed since this was suggested. Look at the new suggestion")
    today = user_today(current_user)
    for session in plan_sessions(plan, db):
        if session.status == "planned" and session.day < today:
            session.status = "skipped"
        elif session.status == "planned":
            db.delete(session)
    plan.end_date = change.end_date
    add_sessions(plan, slots, order, db)
    db.commit()
    return plan_response(plan, current_user, db)
