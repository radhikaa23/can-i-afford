from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.budget import Budget
from app.models.expense import Expense
from app.models.goal import Goal


def build_dashboard_summary(db: Session, user_id: UUID, today: date | None = None) -> dict:
    today = today or date.today()
    period_start = today.replace(day=1)
    if today.month == 12:
        next_month = date(today.year + 1, 1, 1)
    else:
        next_month = date(today.year, today.month + 1, 1)
    period_end = next_month.fromordinal(next_month.toordinal() - 1)

    expenses = (
        db.query(Expense)
        .filter(
            Expense.user_id == user_id,
            Expense.transaction_date >= period_start,
            Expense.transaction_date <= period_end,
        )
        .all()
    )
    income_total = sum(
        (row.amount for row in expenses if row.transaction_type == "income"), Decimal("0.00")
    )
    expense_total = sum(
        (row.amount for row in expenses if row.transaction_type == "expense"), Decimal("0.00")
    )

    budgets = (
        db.query(Budget)
        .filter(
            Budget.user_id == user_id,
            Budget.start_date <= period_end,
            Budget.end_date >= period_start,
        )
        .order_by(Budget.start_date, Budget.category)
        .all()
    )
    budget_usage = []
    for budget in budgets:
        spent = sum(
            (
                row.amount
                for row in db.query(Expense).filter(
                    Expense.user_id == user_id,
                    Expense.transaction_type == "expense",
                    Expense.category.ilike(budget.category),
                    Expense.transaction_date >= budget.start_date,
                    Expense.transaction_date <= budget.end_date,
                ).all()
            ),
            Decimal("0.00"),
        )
        percent = (spent * Decimal("100") / budget.budget_amount) if budget.budget_amount else Decimal("0")
        budget_usage.append(
            {
                "budget_id": budget.id,
                "category": budget.category,
                "budget_amount": budget.budget_amount,
                "spent_amount": spent,
                "remaining_amount": max(budget.budget_amount - spent, Decimal("0.00")),
                "usage_percent": percent.quantize(Decimal("0.01")),
            }
        )

    goals = db.query(Goal).filter(Goal.user_id == user_id).order_by(Goal.created_at.desc()).all()
    goal_progress = [
        {
            "goal_id": goal.id,
            "title": goal.title,
            "target_amount": goal.target_amount,
            "current_amount": goal.current_amount,
            "progress_percent": (
                (goal.current_amount * Decimal("100") / goal.target_amount).quantize(Decimal("0.01"))
                if goal.target_amount
                else Decimal("0.00")
            ),
            "deadline": goal.deadline,
            "status": goal.status,
        }
        for goal in goals
    ]

    return {
        "period_start": period_start,
        "period_end": period_end,
        "total_income": income_total,
        "total_expenses": expense_total,
        "balance": income_total - expense_total,
        "budget_usage": budget_usage,
        "goal_progress": goal_progress,
    }
