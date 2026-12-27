"""
Spending tools for TaskPilot Finance AI.

Retrieves expense (and optional budget) data through an injected
FinancialRepository scoped to the authenticated `user_id`, then delegates
all calculations to app.finance.spending_engine.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.finance.spending_engine import (
    analyse_spending_trends as _engine_analyse_trends,
    calculate_category_spending,
    generate_spending_insights as _engine_spending_insights,
    generate_spending_summary as _engine_spending_summary,
    identify_top_spending_categories,
)
from app.tools._common import (
    FinancialRepository,
    error_result,
    ok_result,
    require_user_id,
)


# ---------------------------------------------------------------------------
# Input schemas
# ---------------------------------------------------------------------------

class SpendingSummaryInput(BaseModel):
    period: Optional[str] = Field(default=None, description="Optional YYYY-MM calendar month.")
    period_start: Optional[str] = Field(default=None, description="Optional ISO-8601 start date.")
    period_end: Optional[str] = Field(default=None, description="Optional ISO-8601 end date.")
    previous_period: Optional[str] = Field(default=None, description="Optional previous YYYY-MM month.")
    previous_period_start: Optional[str] = Field(default=None)
    previous_period_end: Optional[str] = Field(default=None)
    include_budgets: bool = Field(default=True, description="Include budget comparison if budgets exist.")
    top_categories_limit: int = Field(default=5, ge=1, description="Max top categories to return.")


class PeriodFilterInput(BaseModel):
    period: Optional[str] = Field(default=None, description="Optional YYYY-MM calendar month.")
    period_start: Optional[str] = Field(default=None, description="Optional ISO-8601 start date.")
    period_end: Optional[str] = Field(default=None, description="Optional ISO-8601 end date.")


class TopCategoriesInput(BaseModel):
    limit: int = Field(default=5, ge=1, description="Maximum number of top categories.")
    period: Optional[str] = Field(default=None)
    period_start: Optional[str] = Field(default=None)
    period_end: Optional[str] = Field(default=None)


class SpendingTrendsInput(BaseModel):
    current_period: Optional[str] = Field(default=None)
    current_start: Optional[str] = Field(default=None)
    current_end: Optional[str] = Field(default=None)
    previous_period: Optional[str] = Field(default=None)
    previous_start: Optional[str] = Field(default=None)
    previous_end: Optional[str] = Field(default=None)


class SpendingInsightsInput(BaseModel):
    period: Optional[str] = Field(default=None)
    period_start: Optional[str] = Field(default=None)
    period_end: Optional[str] = Field(default=None)
    previous_period: Optional[str] = Field(default=None)
    previous_period_start: Optional[str] = Field(default=None)
    previous_period_end: Optional[str] = Field(default=None)
    include_budgets: bool = Field(default=True)


# ---------------------------------------------------------------------------
# Tool factory (user_id is bound; never exposed to the LLM)
# ---------------------------------------------------------------------------

def _has_period(
    period: Optional[str],
    period_start: Optional[str],
    period_end: Optional[str],
) -> bool:
    return bool(period or (period_start and period_end))


def create_spending_tools(
    repository: FinancialRepository,
    user_id: str,
) -> List[StructuredTool]:
    """Create spending analysis tools bound to an authenticated user."""
    bound_user_id = require_user_id(user_id)

    def _get_spending_summary(
        period: Optional[str] = None,
        period_start: Optional[str] = None,
        period_end: Optional[str] = None,
        previous_period: Optional[str] = None,
        previous_period_start: Optional[str] = None,
        previous_period_end: Optional[str] = None,
        include_budgets: bool = True,
        top_categories_limit: int = 5,
    ) -> Dict[str, Any]:
        try:
            expenses = repository.get_expenses(
                bound_user_id,
                period=period,
                period_start=period_start,
                period_end=period_end,
            )
            previous_expenses = None
            if _has_period(previous_period, previous_period_start, previous_period_end):
                previous_expenses = repository.get_expenses(
                    bound_user_id,
                    period=previous_period,
                    period_start=previous_period_start,
                    period_end=previous_period_end,
                )
            budgets = (
                repository.get_budgets(bound_user_id, period=period)
                if include_budgets
                else None
            )
            result = _engine_spending_summary(
                expenses=expenses,
                period=period,
                period_start=period_start,
                period_end=period_end,
                previous_expenses=previous_expenses,
                budgets=budgets,
                top_categories_limit=top_categories_limit,
            )
            return ok_result("get_spending_summary", result)
        except (ValueError, TypeError, RuntimeError) as exc:
            return error_result("get_spending_summary", exc)

    def _get_category_spending(
        period: Optional[str] = None,
        period_start: Optional[str] = None,
        period_end: Optional[str] = None,
    ) -> Dict[str, Any]:
        try:
            expenses = repository.get_expenses(
                bound_user_id,
                period=period,
                period_start=period_start,
                period_end=period_end,
            )
            result = calculate_category_spending(
                expenses=expenses,
                period=period,
                period_start=period_start,
                period_end=period_end,
            )
            return ok_result("get_category_spending", result)
        except (ValueError, TypeError, RuntimeError) as exc:
            return error_result("get_category_spending", exc)

    def _get_top_spending_categories(
        limit: int = 5,
        period: Optional[str] = None,
        period_start: Optional[str] = None,
        period_end: Optional[str] = None,
    ) -> Dict[str, Any]:
        try:
            expenses = repository.get_expenses(
                bound_user_id,
                period=period,
                period_start=period_start,
                period_end=period_end,
            )
            result = identify_top_spending_categories(
                expenses=expenses,
                limit=limit,
                period=period,
                period_start=period_start,
                period_end=period_end,
            )
            return ok_result("get_top_spending_categories", result)
        except (ValueError, TypeError, RuntimeError) as exc:
            return error_result("get_top_spending_categories", exc)

    def _analyse_spending_trends(
        current_period: Optional[str] = None,
        current_start: Optional[str] = None,
        current_end: Optional[str] = None,
        previous_period: Optional[str] = None,
        previous_start: Optional[str] = None,
        previous_end: Optional[str] = None,
    ) -> Dict[str, Any]:
        try:
            current_expenses = repository.get_expenses(
                bound_user_id,
                period=current_period,
                period_start=current_start,
                period_end=current_end,
            )
            previous_expenses = repository.get_expenses(
                bound_user_id,
                period=previous_period,
                period_start=previous_start,
                period_end=previous_end,
            )
            result = _engine_analyse_trends(
                current_expenses=current_expenses,
                previous_expenses=previous_expenses,
            )
            return ok_result("analyse_spending_trends", result)
        except (ValueError, TypeError, RuntimeError) as exc:
            return error_result("analyse_spending_trends", exc)

    def _get_spending_insights(
        period: Optional[str] = None,
        period_start: Optional[str] = None,
        period_end: Optional[str] = None,
        previous_period: Optional[str] = None,
        previous_period_start: Optional[str] = None,
        previous_period_end: Optional[str] = None,
        include_budgets: bool = True,
    ) -> Dict[str, Any]:
        try:
            expenses = repository.get_expenses(
                bound_user_id,
                period=period,
                period_start=period_start,
                period_end=period_end,
            )
            previous_expenses = None
            if _has_period(previous_period, previous_period_start, previous_period_end):
                previous_expenses = repository.get_expenses(
                    bound_user_id,
                    period=previous_period,
                    period_start=previous_period_start,
                    period_end=previous_period_end,
                )
            budgets = (
                repository.get_budgets(bound_user_id, period=period)
                if include_budgets
                else None
            )
            result = _engine_spending_insights(
                expenses=expenses,
                period=period,
                period_start=period_start,
                period_end=period_end,
                previous_expenses=previous_expenses,
                budgets=budgets,
            )
            return ok_result("get_spending_insights", result)
        except (ValueError, TypeError, RuntimeError) as exc:
            return error_result("get_spending_insights", exc)

    return [
        StructuredTool.from_function(
            func=_get_spending_summary,
            name="get_spending_summary",
            description="Generate a spending summary with category totals, daily average, top categories, optional trends/budgets, and insights.",
            args_schema=SpendingSummaryInput,
        ),
        StructuredTool.from_function(
            func=_get_category_spending,
            name="get_category_spending",
            description="Calculate total spending grouped by category for the selected period.",
            args_schema=PeriodFilterInput,
        ),
        StructuredTool.from_function(
            func=_get_top_spending_categories,
            name="get_top_spending_categories",
            description="Return the top N spending categories ranked by amount.",
            args_schema=TopCategoriesInput,
        ),
        StructuredTool.from_function(
            func=_analyse_spending_trends,
            name="analyse_spending_trends",
            description="Compare current-period spending against previous-period spending.",
            args_schema=SpendingTrendsInput,
        ),
        StructuredTool.from_function(
            func=_get_spending_insights,
            name="get_spending_insights",
            description="Generate deterministic spending insights for the selected period.",
            args_schema=SpendingInsightsInput,
        ),
    ]
