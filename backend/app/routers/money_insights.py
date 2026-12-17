"""Budgets, savings goals and findings, and the AI requests of Money."""

import calendar
import hashlib

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..ai import gateway, money_categories, money_questions  # noqa: F401  Registers the AI job handlers.
from ..database import get_db
from ..models import MoneyBudget, MoneyTransaction, SavingsGoal, User
from ..money_schemas import (
    AcceptedCategories, BudgetResponse, BudgetSet, CategoryRequest, FindingsResponse, MoneyQuestion, MonthRequest, RepeatDecision,
    SavingsGoalCreate, SavingsGoalResponse, SavingsGoalUpdate,
)
from ..security import get_current_active_user
from ..services.money_budgets import budget_statuses, goal_status
from ..services.money_merchants import Merchants, remember
from ..services.money_patterns import (
    compare_months, estimate_month, estimate_next_month, find_repeated, find_unusual, full_months, look_back, payments, possible_saving, rising,
)
from ..services.user_time import user_today
from .ai import AIJobResponse
from .money import owned_batch


router = APIRouter(tags=["Money"])


def chosen_currency(currency: str = Query(default="INR", pattern="^[A-Za-z]{3}$")) -> str:
    return currency.upper()


def budget_list(db: Session, user: User, currency: str) -> list[dict]:
    return [{
        "id": item.budget.id, "category": item.budget.category, "currency": item.budget.currency, "amount": item.budget.amount,
        "spent": item.spent, "remaining": item.remaining, "percent": item.percent, "state": item.state, "estimate": item.estimate, "pace": item.pace,
    } for item in budget_statuses(db, user.id, currency, user_today(user))]


@router.get("/money/budgets", response_model=list[BudgetResponse])
def list_budgets(currency: str = Depends(chosen_currency), db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    return budget_list(db, current_user, currency)


@router.put("/money/budgets", response_model=list[BudgetResponse])
def set_budget(payload: BudgetSet, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    """Set or replace the monthly limit of one category. It counts for every month until it is changed."""
    statement = insert(MoneyBudget).values(user_id=current_user.id, **payload.model_dump())
    db.execute(statement.on_conflict_do_update(
        constraint="uq_money_budgets_user_currency_category", set_={"amount": payload.amount, "updated_at": func.now()},
    ))
    db.commit()
    return budget_list(db, current_user, payload.currency)


@router.delete("/money/budgets/{budget_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_budget(budget_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    budget = db.scalar(select(MoneyBudget).where(MoneyBudget.id == budget_id, MoneyBudget.user_id == current_user.id))
    if budget is None:
        raise HTTPException(status_code=404, detail="Budget not found")
    db.delete(budget)
    db.commit()
    return Response(status_code=204)


def owned_savings_goal(goal_id: int, user_id: int, db: Session) -> SavingsGoal:
    goal = db.scalar(select(SavingsGoal).where(SavingsGoal.id == goal_id, SavingsGoal.user_id == user_id))
    if goal is None:
        raise HTTPException(status_code=404, detail="Savings goal not found")
    return goal


def goal_response(goal: SavingsGoal, user: User) -> dict:
    found = goal_status(goal, user_today(user))
    return {
        "id": goal.id, "name": goal.name, "currency": goal.currency, "target_amount": goal.target_amount, "saved_amount": goal.saved_amount,
        "target_date": goal.target_date, "remaining": found.remaining, "percent": found.percent,
        "months_left": found.months_left, "per_month": found.per_month,
    }


@router.get("/money/goals", response_model=list[SavingsGoalResponse])
def list_savings_goals(db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    goals = db.scalars(select(SavingsGoal).where(SavingsGoal.user_id == current_user.id).order_by(SavingsGoal.id))
    return [goal_response(goal, current_user) for goal in goals]


@router.post("/money/goals", response_model=SavingsGoalResponse, status_code=status.HTTP_201_CREATED)
def create_savings_goal(payload: SavingsGoalCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    goal = SavingsGoal(user_id=current_user.id, **payload.model_dump())
    db.add(goal)
    db.commit()
    db.refresh(goal)
    return goal_response(goal, current_user)


@router.patch("/money/goals/{goal_id}", response_model=SavingsGoalResponse)
def update_savings_goal(
    goal_id: int, payload: SavingsGoalUpdate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    goal = owned_savings_goal(goal_id, current_user.id, db)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(goal, field, value)
    db.commit()
    db.refresh(goal)
    return goal_response(goal, current_user)


@router.delete("/money/goals/{goal_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_savings_goal(goal_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    db.delete(owned_savings_goal(goal_id, current_user.id, db))
    db.commit()
    return Response(status_code=204)


@router.get("/money/findings", response_model=FindingsResponse)
def read_findings(currency: str = Depends(chosen_currency), db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    """Everything the records show about this month, worked out without AI."""
    today, user_id = user_today(current_user), current_user.id
    found = payments(db, user_id, currency, look_back(today), today)
    repeated = find_repeated(found, Merchants(db, user_id), today)
    unusual = find_unusual(found, today.replace(day=1), today, {number for item in repeated for number in item.payment_ids})
    comparison = compare_months(db, user_id, currency, today.year, today.month, today)
    months = full_months(db, user_id, currency, today)
    return {
        "currency": currency, "today": today,
        "comparison": {
            "first": comparison.first, "last": comparison.last, "earlier_first": comparison.earlier_first, "earlier_last": comparison.earlier_last,
            "same_days": comparison.same_days, "comparable": bool(comparison.now.count and comparison.before.count),
            "spent_before": comparison.before.expenses, "spent_now": comparison.now.expenses,
            "changes": [{"category": item.category, "before": item.before, "now": item.now} for item in comparison.changes],
        },
        "repeated": repeated, "repeated_per_month": sum(item.monthly for item in repeated if not item.stopped),
        "unusual": [{
            "transaction_id": item.payment.id, "day": item.payment.day, "description": item.payment.description, "category": item.payment.category,
            "amount": item.payment.amount, "usual": item.usual, "times": item.times,
        } for item in unusual],
        "rising": [{"category": category, "amounts": amounts} for category, amounts in rising(months)],
        "full_months": len(months), "this_month": estimate_month(db, user_id, currency, today),
        "next_month": estimate_next_month(db, user_id, currency, today), "saving": possible_saving(db, user_id, currency, today),
    }


@router.put("/money/repeated", status_code=status.HTTP_204_NO_CONTENT)
def decide_repeated(payload: RepeatDecision, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    """Remember whether payments to this name really repeat."""
    if not remember(db, current_user.id, None, payload.key, repeats=payload.repeats):
        raise HTTPException(status_code=422, detail="This name has no words to remember")
    db.commit()
    return Response(status_code=204)


@router.post("/money/transactions/categories", status_code=status.HTTP_204_NO_CONTENT)
def accept_categories(payload: AcceptedCategories, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    """Save the suggestions that the owner chose, and use them for the same names from now on."""
    wanted = {item.transaction_id: item for item in payload.items}
    rows = list(db.scalars(select(MoneyTransaction).where(
        MoneyTransaction.user_id == current_user.id, MoneyTransaction.id.in_(wanted),
    ).order_by(MoneyTransaction.id).with_for_update()))
    if len(rows) != len(wanted):
        raise HTTPException(status_code=404, detail="Transaction not found")
    for row in rows:
        # A category that the owner set in the meantime stays.
        if row.category_source in {"user", "rule"}:
            continue
        row.category, row.category_source = wanted[row.id].category, "ai"
        row.merchant = " ".join((wanted[row.id].merchant or "").split()) or row.merchant
        remember(db, current_user.id, row.merchant, row.description, category=row.category)
    db.commit()
    return Response(status_code=204)


@router.post("/ai/money/categories", response_model=AIJobResponse, status_code=status.HTTP_202_ACCEPTED)
def suggest_categories(payload: CategoryRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    if payload.batch_id is not None and owned_batch(payload.batch_id, current_user.id, db).status != "awaiting_review":
        raise HTTPException(status_code=409, detail="This import is no longer waiting for review")
    return gateway.submit(
        db, current_user, "money_categories", payload.model_dump(), f"money_categories:{current_user.id}:{payload.batch_id or 'saved'}",
    )


@router.post("/ai/money/ask", response_model=AIJobResponse, status_code=status.HTTP_202_ACCEPTED)
def ask_about_money(payload: MoneyQuestion, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    digest = hashlib.sha256(payload.question.encode()).hexdigest()[:16]
    return gateway.submit(
        db, current_user, "money_question", payload.model_dump() | {"today": user_today(current_user).isoformat()},
        f"money_question:{current_user.id}:{payload.currency}:{digest}",
    )


@router.post("/ai/money/explain", response_model=AIJobResponse, status_code=status.HTTP_202_ACCEPTED)
def explain_month(payload: MonthRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    """Explain what changed in one month. The calculation is fixed, so the model only writes sentences."""
    return gateway.submit(db, current_user, "money_question", {
        "question": f"{calendar.month_name[payload.month]} {payload.year}", "currency": payload.currency,
        "today": user_today(current_user).isoformat(), "calculation": "compare",
    }, f"money_month:{current_user.id}:{payload.currency}:{payload.year}-{payload.month}")
