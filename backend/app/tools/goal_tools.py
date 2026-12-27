"""
Goal tools for TaskPilot Finance AI.

Thin LangChain StructuredTool wrappers over app.finance.goal_engine.
All calculations stay inside goal_engine.py; monetary values are preserved
as Decimal strings in outputs.
"""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.finance.goal_engine import (
    calculate_goal_progress as _engine_goal_progress,
    calculate_goal_remaining,
    calculate_required_monthly_saving,
    distribute_savings_across_goals,
    evaluate_goal_feasibility as _engine_goal_feasibility,
    evaluate_goal_priority,
    generate_custom_goal_plan,
    generate_goal_from_template,
    generate_goal_summary,
)
from app.tools._common import MoneyInput, error_result, ok_result, parse_money


# ---------------------------------------------------------------------------
# Input schemas
# ---------------------------------------------------------------------------

class GoalProgressInput(BaseModel):
    current_amount: MoneyInput = Field(..., description="Amount saved so far.")
    target_amount: MoneyInput = Field(..., description="Target goal amount (must be positive).")


class GoalFeasibilityInput(BaseModel):
    target_amount: MoneyInput = Field(...)
    current_amount: MoneyInput = Field(default="0")
    available_monthly_savings: MoneyInput = Field(...)
    months: Optional[int] = Field(default=None, description="Number of months (or use target_date).")
    target_date: Optional[str] = Field(default=None, description="ISO-8601 target date.")
    as_of_date: Optional[str] = Field(default=None, description="Optional ISO-8601 reference date.")


class GoalSavingPlanInput(BaseModel):
    target_amount: MoneyInput = Field(...)
    current_amount: MoneyInput = Field(default="0")
    months: Optional[int] = Field(default=None)
    target_date: Optional[str] = Field(default=None)
    as_of_date: Optional[str] = Field(default=None)


class PrioritizeGoalsInput(BaseModel):
    goals: List[Dict[str, Any]] = Field(..., description="List of goal dicts to rank.")
    available_monthly_savings: Optional[MoneyInput] = Field(
        default=None,
        description="If provided, also distributes monthly savings across the goals.",
    )
    strategy: Literal["priority", "proportional"] = Field(default="priority")
    as_of_date: Optional[str] = Field(default=None)


class GenerateGoalPlanInput(BaseModel):
    template_id: Optional[str] = Field(
        default=None,
        description="Optional template ID (vehicle, gadget, emergency_fund, travel). Omit for custom goal.",
    )
    params: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Template parameters when template_id is provided.",
    )
    name: Optional[str] = Field(default=None, description="Name for custom goal.")
    target_amount: Optional[MoneyInput] = Field(default=None, description="Base target for custom goal.")
    current_savings: MoneyInput = Field(default="0")
    target_date: Optional[str] = Field(default=None)
    available_monthly_savings: Optional[MoneyInput] = Field(default=None)
    additional_costs: MoneyInput = Field(default="0")
    notes: Optional[str] = Field(default=None)
    as_of_date: Optional[str] = Field(default=None)


class GoalInsightsInput(BaseModel):
    goal: Dict[str, Any] = Field(..., description="Goal dict with name, target_amount, current_amount/current_savings, etc.")
    available_monthly_savings: Optional[MoneyInput] = Field(default=None)
    previous_required_monthly: Optional[MoneyInput] = Field(default=None)
    expected_progress_pct: Optional[MoneyInput] = Field(default=None)
    as_of_date: Optional[str] = Field(default=None)
    approaching_days: int = Field(default=30)
    currency: str = Field(default="INR")


# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------

def _calculate_goal_progress(
    current_amount: MoneyInput,
    target_amount: MoneyInput,
) -> Dict[str, Any]:
    try:
        current_d = parse_money(current_amount, "current_amount")
        target_d = parse_money(target_amount, "target_amount")
        progress_pct = _engine_goal_progress(current_d, target_d)
        remaining = calculate_goal_remaining(target_d, current_d)
        return ok_result(
            "calculate_goal_progress",
            {
                "current_amount": current_d,
                "target_amount": target_d,
                "remaining_amount": remaining,
                "progress_pct": progress_pct,
            },
        )
    except (ValueError, TypeError) as exc:
        return error_result("calculate_goal_progress", exc)


def _evaluate_goal_feasibility(
    target_amount: MoneyInput,
    available_monthly_savings: MoneyInput,
    current_amount: MoneyInput = "0",
    months: Optional[int] = None,
    target_date: Optional[str] = None,
    as_of_date: Optional[str] = None,
) -> Dict[str, Any]:
    try:
        result = _engine_goal_feasibility(
            target_amount=parse_money(target_amount, "target_amount"),
            current_amount=parse_money(current_amount, "current_amount"),
            available_monthly_savings=parse_money(
                available_monthly_savings, "available_monthly_savings"
            ),
            months=months,
            target_date=target_date,
            as_of_date=as_of_date,
        )
        return ok_result("evaluate_goal_feasibility", result)
    except (ValueError, TypeError) as exc:
        return error_result("evaluate_goal_feasibility", exc)


def _calculate_goal_saving_plan(
    target_amount: MoneyInput,
    current_amount: MoneyInput = "0",
    months: Optional[int] = None,
    target_date: Optional[str] = None,
    as_of_date: Optional[str] = None,
) -> Dict[str, Any]:
    try:
        target_d = parse_money(target_amount, "target_amount")
        current_d = parse_money(current_amount, "current_amount")
        remaining = calculate_goal_remaining(target_d, current_d)
        required_monthly = calculate_required_monthly_saving(
            target_amount=target_d,
            current_amount=current_d,
            months=months,
            target_date=target_date,
            as_of_date=as_of_date,
        )
        return ok_result(
            "calculate_goal_saving_plan",
            {
                "target_amount": target_d,
                "current_amount": current_d,
                "remaining_amount": remaining,
                "required_monthly_saving": required_monthly,
                "months": months,
                "target_date": target_date,
            },
        )
    except (ValueError, TypeError) as exc:
        return error_result("calculate_goal_saving_plan", exc)


def _prioritize_financial_goals(
    goals: List[Dict[str, Any]],
    available_monthly_savings: Optional[MoneyInput] = None,
    strategy: Literal["priority", "proportional"] = "priority",
    as_of_date: Optional[str] = None,
) -> Dict[str, Any]:
    try:
        priorities = [
            evaluate_goal_priority(goal, as_of_date=as_of_date) for goal in goals
        ]
        priorities.sort(key=lambda item: item["priority_score"], reverse=True)

        distribution = None
        if available_monthly_savings is not None:
            distribution = distribute_savings_across_goals(
                available_monthly_savings=parse_money(
                    available_monthly_savings, "available_monthly_savings"
                ),
                goals=goals,
                as_of_date=as_of_date,
                strategy=strategy,
            )

        return ok_result(
            "prioritize_financial_goals",
            {"priorities": priorities, "distribution": distribution},
        )
    except (ValueError, TypeError) as exc:
        return error_result("prioritize_financial_goals", exc)


def _generate_goal_plan(
    template_id: Optional[str] = None,
    params: Optional[Dict[str, Any]] = None,
    name: Optional[str] = None,
    target_amount: Optional[MoneyInput] = None,
    current_savings: MoneyInput = "0",
    target_date: Optional[str] = None,
    available_monthly_savings: Optional[MoneyInput] = None,
    additional_costs: MoneyInput = "0",
    notes: Optional[str] = None,
    as_of_date: Optional[str] = None,
) -> Dict[str, Any]:
    try:
        if template_id is not None:
            result = generate_goal_from_template(template_id, params or {})
        else:
            if not name or target_amount is None:
                raise ValueError(
                    "Provide template_id and params, or provide name and target_amount for a custom goal."
                )
            result = generate_custom_goal_plan(
                name=name,
                target_amount=parse_money(target_amount, "target_amount"),
                current_savings=parse_money(current_savings, "current_savings"),
                target_date=target_date,
                available_monthly_savings=(
                    parse_money(available_monthly_savings, "available_monthly_savings")
                    if available_monthly_savings is not None
                    else None
                ),
                additional_costs=parse_money(additional_costs, "additional_costs"),
                as_of_date=as_of_date,
                notes=notes,
            )
        return ok_result("generate_goal_plan", result)
    except (ValueError, TypeError) as exc:
        return error_result("generate_goal_plan", exc)


def _get_goal_insights(
    goal: Dict[str, Any],
    available_monthly_savings: Optional[MoneyInput] = None,
    previous_required_monthly: Optional[MoneyInput] = None,
    expected_progress_pct: Optional[MoneyInput] = None,
    as_of_date: Optional[str] = None,
    approaching_days: int = 30,
    currency: str = "INR",
) -> Dict[str, Any]:
    try:
        result = generate_goal_summary(
            goal=goal,
            available_monthly_savings=(
                parse_money(available_monthly_savings, "available_monthly_savings")
                if available_monthly_savings is not None
                else None
            ),
            previous_required_monthly=(
                parse_money(previous_required_monthly, "previous_required_monthly")
                if previous_required_monthly is not None
                else None
            ),
            expected_progress_pct=(
                parse_money(expected_progress_pct, "expected_progress_pct")
                if expected_progress_pct is not None
                else None
            ),
            as_of_date=as_of_date,
            approaching_days=approaching_days,
            currency=currency,
        )
        return ok_result("get_goal_insights", result)
    except (ValueError, TypeError) as exc:
        return error_result("get_goal_insights", exc)


# ---------------------------------------------------------------------------
# Tool registration
# ---------------------------------------------------------------------------

calculate_goal_progress = StructuredTool.from_function(
    func=_calculate_goal_progress,
    name="calculate_goal_progress",
    description="Calculate completion percentage and remaining amount for a financial goal.",
    args_schema=GoalProgressInput,
)

evaluate_goal_feasibility = StructuredTool.from_function(
    func=_evaluate_goal_feasibility,
    name="evaluate_goal_feasibility",
    description="Evaluate whether a financial goal is achievable within the deadline given monthly savings.",
    args_schema=GoalFeasibilityInput,
)

calculate_goal_saving_plan = StructuredTool.from_function(
    func=_calculate_goal_saving_plan,
    name="calculate_goal_saving_plan",
    description="Calculate the required monthly saving needed to reach a goal by a target date or month count.",
    args_schema=GoalSavingPlanInput,
)

prioritize_financial_goals = StructuredTool.from_function(
    func=_prioritize_financial_goals,
    name="prioritize_financial_goals",
    description="Score and rank multiple goals and optionally distribute available monthly savings across them.",
    args_schema=PrioritizeGoalsInput,
)

generate_goal_plan = StructuredTool.from_function(
    func=_generate_goal_plan,
    name="generate_goal_plan",
    description="Generate a structured goal plan from a template ID or custom goal details.",
    args_schema=GenerateGoalPlanInput,
)

get_goal_insights = StructuredTool.from_function(
    func=_get_goal_insights,
    name="get_goal_insights",
    description="Generate a structured goal summary including alerts for deadlines, feasibility, and schedule drift.",
    args_schema=GoalInsightsInput,
)

GOAL_TOOLS: List[StructuredTool] = [
    calculate_goal_progress,
    evaluate_goal_feasibility,
    calculate_goal_saving_plan,
    prioritize_financial_goals,
    generate_goal_plan,
    get_goal_insights,
]


def get_goal_tools() -> List[StructuredTool]:
    """Return all goal StructuredTool instances."""
    return list(GOAL_TOOLS)
