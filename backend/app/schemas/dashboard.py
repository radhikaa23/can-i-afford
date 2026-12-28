from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel


class BudgetUsage(BaseModel):
    budget_id: UUID
    category: str
    budget_amount: Decimal
    spent_amount: Decimal
    remaining_amount: Decimal
    usage_percent: Decimal


class GoalProgress(BaseModel):
    goal_id: UUID
    title: str
    target_amount: Decimal
    current_amount: Decimal
    progress_percent: Decimal
    deadline: date | None
    status: str


class DashboardSummary(BaseModel):
    period_start: date
    period_end: date
    total_income: Decimal
    total_expenses: Decimal
    balance: Decimal
    budget_usage: list[BudgetUsage]
    goal_progress: list[GoalProgress]
