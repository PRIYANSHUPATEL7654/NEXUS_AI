from collections import defaultdict
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..learn_schemas import (
    GoalResults, LearningGoalCreate, LearningGoalResponse, LearningGoalUpdate,
    LearningProgressCreate, LearningProgressResponse, LearningTopicCreate,
    LearningTopicResponse, LearningTopicUpdate, QuizAnswerCreate,
    QuizAnswerResponse, QuizGenerateRequest, QuizMark, QuizQuestionResponse,
    QuizReadyDocumentResponse, QuizScoreResponse, SkillGapResponse,
    TopicQuizReadinessResponse, TopicResult, WeekOfLearning,
)
from ..models import (
    KnowledgeDocument, LearningGoal, LearningProgressEntry, LearningTopic,
    QuizAttempt, QuizQuestion, StudyPlan, StudySession, User,
)
from ..security import get_current_active_user
from ..services.passages import document_parts
from ..services.quiz_generation import QuizGenerationError, fingerprint, generate_quiz, quiz_readiness
from ..services.quiz_results import first_answers, percent, same_answer, topic_results, weekly_answers
from ..services.user_time import user_timezone


router = APIRouter(prefix="/learn", tags=["Learn"])
SAME_TITLE = "This goal already has a topic with that title"


def owned_goal(goal_id: int, user_id: int, db: Session) -> LearningGoal:
    goal = db.scalar(select(LearningGoal).where(LearningGoal.id == goal_id, LearningGoal.user_id == user_id))
    if goal is None:
        raise HTTPException(status_code=404, detail="Learning goal not found")
    return goal


def owned_topic(topic_id: int, user_id: int, db: Session) -> LearningTopic:
    topic = db.scalar(select(LearningTopic).where(LearningTopic.id == topic_id, LearningTopic.user_id == user_id))
    if topic is None:
        raise HTTPException(status_code=404, detail="Learning topic not found")
    return topic


def owned_question(question_id: int, user_id: int, db: Session) -> QuizQuestion:
    question = db.scalar(select(QuizQuestion).where(QuizQuestion.id == question_id, QuizQuestion.user_id == user_id))
    if question is None:
        raise HTTPException(status_code=404, detail="Quiz question not found")
    return question


def status_for(level: int, target: int) -> str:
    """The status follows from the level, so the two never contradict each other."""
    return "mastered" if level >= target else "not_started" if level == 0 else "in_progress"


def validate_parent(parent_id: int | None, goal_id: int, user_id: int, db: Session, topic_id: int | None = None) -> None:
    """Allow one level of subtopics inside the same goal."""
    if parent_id is None:
        return
    # Locked, so two requests cannot make two topics the parent of each other.
    db.scalar(select(LearningGoal.id).where(LearningGoal.id == goal_id).with_for_update())
    parent = owned_topic(parent_id, user_id, db)
    db.refresh(parent)
    has_subtopics = topic_id is not None and db.scalar(select(LearningTopic.id).where(LearningTopic.parent_topic_id == topic_id).limit(1))
    if parent.goal_id != goal_id or parent.parent_topic_id is not None or parent.id == topic_id or has_subtopics:
        raise HTTPException(status_code=422, detail="Choose a main topic of the same goal. A subtopic cannot have subtopics")


def validate_owned_document(document_id: int | None, user_id: int, db: Session) -> None:
    if document_id is None:
        return
    exists = db.scalar(select(KnowledgeDocument.id).where(KnowledgeDocument.id == document_id, KnowledgeDocument.user_id == user_id))
    if exists is None:
        raise HTTPException(status_code=404, detail="Source Knowledge document not found")


@router.post("/goals", response_model=LearningGoalResponse, status_code=status.HTTP_201_CREATED)
def create_goal(payload: LearningGoalCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    goal = LearningGoal(user_id=current_user.id, **payload.model_dump())
    db.add(goal)
    db.commit()
    db.refresh(goal)
    return goal


@router.get("/goals", response_model=list[LearningGoalResponse])
def list_goals(goal_status: str | None = Query(default=None, alias="status"), db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    statement = select(LearningGoal).where(LearningGoal.user_id == current_user.id)
    if goal_status:
        if goal_status not in {"active", "paused", "completed"}:
            raise HTTPException(status_code=422, detail="Invalid goal status")
        statement = statement.where(LearningGoal.status == goal_status)
    return list(db.scalars(statement.order_by(LearningGoal.priority.desc(), LearningGoal.created_at.desc())).all())


@router.get("/goals/{goal_id}", response_model=LearningGoalResponse)
def read_goal(goal_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    return owned_goal(goal_id, current_user.id, db)


@router.patch("/goals/{goal_id}", response_model=LearningGoalResponse)
def update_goal(goal_id: int, payload: LearningGoalUpdate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    goal = owned_goal(goal_id, current_user.id, db)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(goal, field, value)
    db.commit()
    db.refresh(goal)
    return goal


@router.delete("/goals/{goal_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_goal(goal_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    db.delete(owned_goal(goal_id, current_user.id, db))
    db.commit()
    return Response(status_code=204)


@router.post("/goals/{goal_id}/topics", response_model=LearningTopicResponse, status_code=status.HTTP_201_CREATED)
def create_topic(goal_id: int, payload: LearningTopicCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    owned_goal(goal_id, current_user.id, db)
    validate_owned_document(payload.source_document_id, current_user.id, db)
    validate_parent(payload.parent_topic_id, goal_id, current_user.id, db)
    topic_status = status_for(payload.current_level, payload.target_level)
    topic = LearningTopic(user_id=current_user.id, goal_id=goal_id, status=topic_status, **payload.model_dump())
    db.add(topic)
    try:
        db.commit()
        db.refresh(topic)
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail=SAME_TITLE) from error
    return topic


@router.get("/goals/{goal_id}/topics", response_model=list[LearningTopicResponse])
def list_topics(goal_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    owned_goal(goal_id, current_user.id, db)
    return list(db.scalars(select(LearningTopic).where(LearningTopic.goal_id == goal_id, LearningTopic.user_id == current_user.id).order_by(LearningTopic.created_at)).all())


@router.get("/topics", response_model=list[LearningTopicResponse])
def list_all_topics(db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    """List every topic owned by the current user so IDs never need guessing."""
    return list(db.scalars(select(LearningTopic).where(LearningTopic.user_id == current_user.id).order_by(LearningTopic.created_at.desc())).all())


@router.patch("/topics/{topic_id}", response_model=LearningTopicResponse)
def update_topic(topic_id: int, payload: LearningTopicUpdate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    topic = owned_topic(topic_id, current_user.id, db)
    updates = payload.model_dump(exclude_unset=True)
    if "source_document_id" in updates:
        validate_owned_document(updates["source_document_id"], current_user.id, db)
    if "parent_topic_id" in updates:
        validate_parent(updates["parent_topic_id"], topic.goal_id, current_user.id, db, topic.id)
    wanted = updates.pop("status", None)
    if wanted is not None and wanted != status_for(topic.current_level, updates.get("target_level", topic.target_level)):
        raise HTTPException(status_code=422, detail="The status follows your progress. Record your progress to change it")
    for field, value in updates.items():
        setattr(topic, field, value)
    topic.status = status_for(topic.current_level, topic.target_level)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail=SAME_TITLE) from error
    db.refresh(topic)
    return topic


@router.delete("/topics/{topic_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_topic(topic_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    db.delete(owned_topic(topic_id, current_user.id, db))
    db.commit()
    return Response(status_code=204)


@router.post("/topics/{topic_id}/progress", response_model=LearningProgressResponse, status_code=status.HTTP_201_CREATED)
def record_progress(topic_id: int, payload: LearningProgressCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    topic = owned_topic(topic_id, current_user.id, db)
    entry = LearningProgressEntry(user_id=current_user.id, topic_id=topic.id, **payload.model_dump())
    topic.current_level = payload.progress_percent
    topic.status = status_for(topic.current_level, topic.target_level)
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


@router.get("/topics/{topic_id}/progress", response_model=list[LearningProgressResponse])
def progress_history(topic_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    owned_topic(topic_id, current_user.id, db)
    return list(db.scalars(select(LearningProgressEntry).where(LearningProgressEntry.topic_id == topic_id, LearningProgressEntry.user_id == current_user.id).order_by(LearningProgressEntry.recorded_at.desc())).all())


@router.get("/goals/{goal_id}/skill-gaps", response_model=list[SkillGapResponse])
def skill_gaps(goal_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    owned_goal(goal_id, current_user.id, db)
    topics = db.scalars(select(LearningTopic).where(LearningTopic.goal_id == goal_id, LearningTopic.user_id == current_user.id)).all()
    results = []
    for topic in topics:
        gap = max(0, topic.target_level - topic.current_level)
        action = "Maintain with periodic revision" if gap == 0 else ("Prioritize focused study and a quiz" if gap >= 40 else "Continue practice and review")
        results.append(SkillGapResponse(topic_id=topic.id, topic_title=topic.title, current_level=topic.current_level, target_level=topic.target_level, gap=gap, recommended_action=action))
    return sorted(results, key=lambda item: item.gap, reverse=True)


@router.get("/quiz-ready-documents", response_model=list[QuizReadyDocumentResponse])
def list_quiz_ready_documents(db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    documents = db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.user_id == current_user.id).order_by(KnowledgeDocument.created_at.desc())).all()
    results = []
    for document in documents:
        readiness = quiz_readiness(document_parts(document))
        results.append(QuizReadyDocumentResponse(
            document_id=document.id,
            title=document.title,
            character_count=readiness.character_count,
            sentence_count=readiness.sentence_count,
            keyword_count=readiness.keyword_count,
            quiz_ready=readiness.ready,
            reason=readiness.reason,
        ))
    return results


@router.get("/topics/{topic_id}/quiz/readiness", response_model=TopicQuizReadinessResponse)
def topic_quiz_readiness(topic_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    topic = owned_topic(topic_id, current_user.id, db)
    if topic.source_document is None:
        raise HTTPException(status_code=409, detail="This topic is not linked to a Knowledge document")
    readiness = quiz_readiness(document_parts(topic.source_document))
    return TopicQuizReadinessResponse(
        topic_id=topic.id,
        topic_title=topic.title,
        document_id=topic.source_document.id,
        title=topic.source_document.title,
        character_count=readiness.character_count,
        sentence_count=readiness.sentence_count,
        keyword_count=readiness.keyword_count,
        quiz_ready=readiness.ready,
        reason=readiness.reason,
    )


def answer_view(attempt: QuizAttempt, question: QuizQuestion, counts: bool) -> QuizAnswerResponse:
    return QuizAnswerResponse(
        attempt_id=attempt.id, question_id=question.id, selected_option_index=attempt.selected_option_index,
        answer_text=attempt.answer_text, correct_option_index=question.correct_option_index, right_answer=question.answer_text,
        is_correct=attempt.is_correct, self_marked=attempt.self_marked, counts=counts, explanation=question.explanation,
        quote=question.quote, document_id=question.source_document_id, page_number=question.page_number, section=question.section,
        attempted_at=attempt.attempted_at,
    )


def question_views(questions: list[QuizQuestion], user_id: int, db: Session) -> list[QuizQuestionResponse]:
    """Return questions with the latest answer to each. An unanswered question never shows its right answer."""
    attempts: dict[int, list[QuizAttempt]] = defaultdict(list)
    for attempt in db.scalars(select(QuizAttempt).where(
        QuizAttempt.user_id == user_id, QuizAttempt.question_id.in_([question.id for question in questions]),
    ).order_by(QuizAttempt.id)):
        attempts[attempt.question_id].append(attempt)
    views = []
    for question in questions:
        view = QuizQuestionResponse.model_validate(question)
        if mine := attempts.get(question.id):
            view.last_answer = answer_view(mine[-1], question, counts=len(mine) == 1)
        views.append(view)
    return views


def is_first(attempt: QuizAttempt, db: Session) -> bool:
    return db.scalar(select(QuizAttempt.id).where(
        QuizAttempt.question_id == attempt.question_id, QuizAttempt.id < attempt.id,
    ).limit(1)) is None


@router.post("/topics/{topic_id}/quiz/generate", response_model=list[QuizQuestionResponse], status_code=status.HTTP_201_CREATED)
def create_quiz(topic_id: int, payload: QuizGenerateRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    topic = owned_topic(topic_id, current_user.id, db)
    document = topic.source_document
    if document is None:
        raise HTTPException(status_code=409, detail="Link an owned Knowledge document to this topic before generating a quiz")
    existing = db.execute(select(QuizQuestion.question, QuizQuestion.quote).where(QuizQuestion.topic_id == topic.id)).all()
    try:
        generated = generate_quiz(document_parts(document), payload.question_count, [row.question for row in existing], [row.quote for row in existing if row.quote])
    except QuizGenerationError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    # Two clicks at once make the same questions. The database keeps one of each.
    added = db.scalars(insert(QuizQuestion).values([{
        "user_id": current_user.id, "topic_id": topic.id, "question": item.question, "options": item.options,
        "correct_option_index": item.correct_option_index, "explanation": item.explanation, "quote": item.quote,
        "page_number": item.page_number, "section": item.section, "source_document_id": document.id,
        "generation_method": "local_cloze_v2", "fingerprint": fingerprint(item.question, item.options[item.correct_option_index]),
    } for item in generated]).on_conflict_do_nothing(constraint="uq_quiz_questions_fingerprint").returning(QuizQuestion.id)).all()
    db.commit()
    questions = list(db.scalars(select(QuizQuestion).where(QuizQuestion.id.in_(added)).order_by(QuizQuestion.id)).all())
    return question_views(questions, current_user.id, db)


@router.get("/topics/{topic_id}/quiz", response_model=list[QuizQuestionResponse])
def list_quiz(topic_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    owned_topic(topic_id, current_user.id, db)
    questions = list(db.scalars(select(QuizQuestion).where(
        QuizQuestion.topic_id == topic_id, QuizQuestion.user_id == current_user.id,
    ).order_by(QuizQuestion.created_at.desc(), QuizQuestion.id)).all())
    return question_views(questions, current_user.id, db)


@router.delete("/quiz/questions/{question_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_question(question_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    db.delete(owned_question(question_id, current_user.id, db))
    db.commit()
    return Response(status_code=204)


@router.post("/quiz/questions/{question_id}/answer", response_model=QuizAnswerResponse, status_code=status.HTTP_201_CREATED)
def answer_question(question_id: int, payload: QuizAnswerCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    question = owned_question(question_id, current_user.id, db)
    if (payload.selected_option_index is None) != (question.correct_option_index is None):
        raise HTTPException(status_code=422, detail="Choose an option" if question.options else "Answer this question in words")
    if payload.selected_option_index is not None:
        if payload.selected_option_index >= len(question.options):
            raise HTTPException(status_code=422, detail="Choose one of the options")
        is_correct = payload.selected_option_index == question.correct_option_index
    else:
        # Other words can also be right, so a different answer is not called wrong here.
        same = question.kind != "coding" and same_answer(payload.answer_text or "", question.answer_text or "")
        is_correct = True if same else None
    attempt = QuizAttempt(
        user_id=current_user.id, question_id=question.id, selected_option_index=payload.selected_option_index,
        answer_text=payload.answer_text, is_correct=is_correct,
    )
    db.add(attempt)
    db.commit()
    db.refresh(attempt)
    return answer_view(attempt, question, is_first(attempt, db))


@router.patch("/quiz/attempts/{attempt_id}", response_model=QuizAnswerResponse)
def mark_answer(attempt_id: int, payload: QuizMark, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    """Let the learner mark an answer in words after comparing it with the source."""
    attempt = db.scalar(select(QuizAttempt).where(
        QuizAttempt.id == attempt_id, QuizAttempt.user_id == current_user.id,
    ).with_for_update())
    if attempt is None:
        raise HTTPException(status_code=404, detail="Quiz answer not found")
    if attempt.is_correct is not None and not attempt.self_marked:
        raise HTTPException(status_code=409, detail="This answer was already marked")
    attempt.is_correct, attempt.self_marked = payload.is_correct, True
    db.commit()
    return answer_view(attempt, attempt.question, is_first(attempt, db))


@router.get("/topics/{topic_id}/quiz/score", response_model=QuizScoreResponse)
def quiz_score(topic_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    owned_topic(topic_id, current_user.id, db)
    answers = first_answers(db, current_user.id, [topic_id]).get(topic_id, [])
    return QuizScoreResponse(
        topic_id=topic_id, attempts=len(answers), correct_answers=sum(item.is_correct for item in answers), score_percent=percent(answers),
    )


@router.get("/goals/{goal_id}/results", response_model=GoalResults)
def goal_results(goal_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    """Show weak topics, what to read again and the last eight weeks with any study."""
    owned_goal(goal_id, current_user.id, db)
    topics = list(db.scalars(select(LearningTopic).where(
        LearningTopic.goal_id == goal_id, LearningTopic.user_id == current_user.id,
    ).order_by(LearningTopic.created_at, LearningTopic.id)).all())
    ids = [topic.id for topic in topics]
    zone, zone_name = user_timezone(current_user)
    answered = weekly_answers(db, current_user.id, ids, zone_name)
    entries = db.execute(select(LearningProgressEntry.recorded_at, LearningProgressEntry.study_minutes).where(
        LearningProgressEntry.topic_id.in_(ids), LearningProgressEntry.user_id == current_user.id,
    )).tuples().all()
    sessions = db.execute(select(StudySession.completed_at, StudySession.minutes).join(
        StudyPlan, StudyPlan.id == StudySession.plan_id,
    ).where(StudyPlan.goal_id == goal_id, StudySession.user_id == current_user.id, StudySession.status == "done")).tuples().all()
    minutes: dict = defaultdict(int)
    for moment, spent in [*entries, *sessions]:
        day = moment.astimezone(zone).date()
        minutes[day - timedelta(days=day.weekday())] += spent
    weeks = sorted({*answered, *(week for week, spent in minutes.items() if spent)})[-8:]
    return GoalResults(
        topics=[TopicResult(**item) for item in topic_results(db, current_user.id, topics)],
        weeks=[WeekOfLearning(
            week=week, answered=answered.get(week, (0, 0))[0], correct=answered.get(week, (0, 0))[1], study_minutes=minutes.get(week, 0),
        ) for week in weeks],
    )
