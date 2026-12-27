"""
Budget tools for TaskPilot Finance AI.

Thin LangChain StructuredTool wrappers over app.finance.budget_engine.
All calculations stay inside budget_engine.py; monetary values are preserved
as Decimal strings in outputs.
"""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.finance.budget_engine import (
    calculate_budget_utilization,
    calculate_safe_to_spend as _engine_safe_to_spend,
    evaluate_budget_health as _engine_evaluate_budget_health,
    evaluate_budget_plan as _engine_evaluate_budget_plan,
    generate_50_30_20_budget,
    generate_budget_summary as _engine_budget_summary,
    generate_envelope_budget,
    generate_pay_yourself_first_budget,
    generate_priority_budget,
    generate_zero_based_budget,
)
from app.tools._common import MoneyInput, error_result, ok_result, parse_money


# ---------------------------------------------------------------------------
# Input schemas
# ---------------------------------------------------------------------------

class BudgetSummaryInput(BaseModel):
    monthly_income: MoneyInput = Field(..., description="Monthly income as Decimal string or int.")
    budgets: List[Dict[str, Any]] = Field(default_factory=list, description="Category budget dicts.")
    expenses: List[Dict[str, Any]] = Field(default_factory=list, description="Transaction dicts.")
    currency: str = Field(default="INR", description="Currency code (default INR).")
    essential_expenses: Optional[MoneyInput] = Field(default=None)
    debt_payments: Optional[MoneyInput] = Field(default=None)
    savings: Optional[MoneyInput] = Field(default=None)
    wants: Optional[MoneyInput] = Field(default=None)
    other: Optional[MoneyInput] = Field(default=None)
    period: Optional[str] = Field(default=None, description="Optional YYYY-MM filter.")
    period_start: Optional[str] = Field(default=None, description="Optional ISO-8601 start date.")
    period_end: Optional[str] = Field(default=None, description="Optional ISO-8601 end date.")


class BudgetHealthInput(BaseModel):
    allocated: MoneyInput = Field(..., description="Allocated budget amount.")
    spent: MoneyInput = Field(..., description="Actual spent amount.")
    thresholds: Optional[Dict[str, MoneyInput]] = Field(
        default=None,
        description="Optional thresholds: on_track_max, caution_max, critical_max.",
    )


class SafeToSpendInput(BaseModel):
    income: MoneyInput = Field(..., description="Monthly income.")
    fixed_expenses: MoneyInput = Field(default="0")
    debt_payments: MoneyInput = Field(default="0")
    savings_commitments: MoneyInput = Field(default="0")
    actual_spending: MoneyInput = Field(default="0")
    budget_allocations: Optional[List[Dict[str, Any]]] = Field(default=None)


class BudgetStrategyInput(BaseModel):
    strategy: Literal[
        "50_30_20",
        "zero_based",
        "pay_yourself_first",
        "envelope",
        "priority",
    ] = Field(..., description="Budgeting strategy to generate.")
    income: Optional[MoneyInput] = Field(
        default=None,
        description="Monthly income (required for all strategies except envelope).",
    )
    needs_pct: MoneyInput = Field(default="50")
    wants_pct: MoneyInput = Field(default="30")
    savings_pct: MoneyInput = Field(default="20")
    existing_commitments: Optional[List[Dict[str, Any]]] = Field(default=None)
    category_allocations: Optional[List[Dict[str, Any]]] = Field(default=None)
    savings_target_or_pct: Optional[MoneyInput] = Field(default=None)
    is_percentage: bool = Field(default=False)
    essential_expenses: MoneyInput = Field(default="0")
    debt_obligations: MoneyInput = Field(default="0")
    emergency_savings: MoneyInput = Field(default="0")
    financial_goals: MoneyInput = Field(default="0")
    discretionary: MoneyInput = Field(default="0")
    period: Literal["monthly", "weekly"] = Field(default="monthly")


class EvaluateBudgetPlanInput(BaseModel):
    income: MoneyInput = Field(..., description="Monthly income.")
    allocations: List[Dict[str, Any]] = Field(..., description="List of {category, amount} dicts.")
    essential_expenses: MoneyInput = Field(default="0")
    debt_obligations: MoneyInput = Field(default="0")
    savings_commitments: MoneyInput = Field(default="0")


# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------

def _get_budget_summary(
    monthly_income: MoneyInput,
    budgets: List[Dict[str, Any]] | None = None,
    expenses: List[Dict[str, Any]] | None = None,
    currency: str = "INR",
    essential_expenses: Optional[MoneyInput] = None,
    debt_payments: Optional[MoneyInput] = None,
    savings: Optional[MoneyInput] = None,
    wants: Optional[MoneyInput] = None,
    other: Optional[MoneyInput] = None,
    period: Optional[str] = None,
    period_start: Optional[str] = None,
    period_end: Optional[str] = None,
) -> Dict[str, Any]:
    try:
        result = _engine_budget_summary(
            monthly_income=parse_money(monthly_income, "monthly_income"),
            budgets=budgets or [],
            expenses=expenses or [],
            currency=currency,
            essential_expenses=(
                parse_money(essential_expenses, "essential_expenses")
                if essential_expenses is not None
                else None
            ),
            debt_payments=(
                parse_money(debt_payments, "debt_payments")
                if debt_payments is not None
                else None
            ),
            savings=parse_money(savings, "savings") if savings is not None else None,
            wants=parse_money(wants, "wants") if wants is not None else None,
            other=parse_money(other, "other") if other is not None else None,
            period=period,
            period_start=period_start,
            period_end=period_end,
        )
        return ok_result("get_budget_summary", result)
    except (ValueError, TypeError) as exc:
        return error_result("get_budget_summary", exc)


def _check_budget_health(
    allocated: MoneyInput,
    spent: MoneyInput,
    thresholds: Optional[Dict[str, MoneyInput]] = None,
) -> Dict[str, Any]:
    try:
        allocated_d = parse_money(allocated, "allocated")
        spent_d = parse_money(spent, "spent")
        utilization_pct = calculate_budget_utilization(allocated_d, spent_d)
        parsed_thresholds = (
            {k: parse_money(v, k) for k, v in thresholds.items()}
            if thresholds is not None
            else None
        )
        result = _engine_evaluate_budget_health(utilization_pct, thresholds=parsed_thresholds)
        return ok_result("check_budget_health", result)
    except (ValueError, TypeError) as exc:
        return error_result("check_budget_health", exc)


def _calculate_safe_to_spend(
    income: MoneyInput,
    fixed_expenses: MoneyInput = "0",
    debt_payments: MoneyInput = "0",
    savings_commitments: MoneyInput = "0",
    actual_spending: MoneyInput = "0",
    budget_allocations: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    try:
        result = _engine_safe_to_spend(
            income=parse_money(income, "income"),
            fixed_expenses=parse_money(fixed_expenses, "fixed_expenses"),
            debt_payments=parse_money(debt_payments, "debt_payments"),
            savings_commitments=parse_money(savings_commitments, "savings_commitments"),
            actual_spending=parse_money(actual_spending, "actual_spending"),
            budget_allocations=budget_allocations,
        )
        return ok_result("calculate_safe_to_spend", result)
    except (ValueError, TypeError) as exc:
        return error_result("calculate_safe_to_spend", exc)


def _generate_budget_strategy(
    strategy: Literal[
        "50_30_20",
        "zero_based",
        "pay_yourself_first",
        "envelope",
        "priority",
    ],
    income: Optional[MoneyInput] = None,
    needs_pct: MoneyInput = "50",
    wants_pct: MoneyInput = "30",
    savings_pct: MoneyInput = "20",
    existing_commitments: Optional[List[Dict[str, Any]]] = None,
    category_allocations: Optional[List[Dict[str, Any]]] = None,
    savings_target_or_pct: Optional[MoneyInput] = None,
    is_percentage: bool = False,
    essential_expenses: MoneyInput = "0",
    debt_obligations: MoneyInput = "0",
    emergency_savings: MoneyInput = "0",
    financial_goals: MoneyInput = "0",
    discretionary: MoneyInput = "0",
    period: Literal["monthly", "weekly"] = "monthly",
) -> Dict[str, Any]:
    try:
        if strategy == "50_30_20":
            if income is None:
                raise ValueError("income is required for 50_30_20 strategy")
            result = generate_50_30_20_budget(
                monthly_income=parse_money(income, "income"),
                needs_pct=parse_money(needs_pct, "needs_pct"),
                wants_pct=parse_money(wants_pct, "wants_pct"),
                savings_pct=parse_money(savings_pct, "savings_pct"),
                existing_commitments=existing_commitments,
            )
        elif strategy == "zero_based":
            if income is None:
                raise ValueError("income is required for zero_based strategy")
            if category_allocations is None:
                raise ValueError("category_allocations is required for zero_based strategy")
            result = generate_zero_based_budget(
                income=parse_money(income, "income"),
                category_allocations=category_allocations,
            )
        elif strategy == "pay_yourself_first":
            if income is None:
                raise ValueError("income is required for pay_yourself_first strategy")
            if savings_target_or_pct is None:
                raise ValueError(
                    "savings_target_or_pct is required for pay_yourself_first strategy"
                )
            result = generate_pay_yourself_first_budget(
                income=parse_money(income, "income"),
                savings_target_or_pct=parse_money(
                    savings_target_or_pct, "savings_target_or_pct"
                ),
                essential_expenses=parse_money(essential_expenses, "essential_expenses"),
                debt_obligations=parse_money(debt_obligations, "debt_obligations"),
                is_percentage=is_percentage,
            )
        elif strategy == "envelope":
            if category_allocations is None:
                raise ValueError("category_allocations is required for envelope strategy")
            result = generate_envelope_budget(
                category_allocations=category_allocations,
                period=period,
            )
        elif strategy == "priority":
            if income is None:
                raise ValueError("income is required for priority strategy")
            result = generate_priority_budget(
                income=parse_money(income, "income"),
                essential_expenses=parse_money(essential_expenses, "essential_expenses"),
                debt_obligations=parse_money(debt_obligations, "debt_obligations"),
                emergency_savings=parse_money(emergency_savings, "emergency_savings"),
                financial_goals=parse_money(financial_goals, "financial_goals"),
                discretionary=parse_money(discretionary, "discretionary"),
            )
        else:
            raise ValueError(f"Unsupported budget strategy: {strategy!r}")

        return ok_result("generate_budget_strategy", result)
    except (ValueError, TypeError) as exc:
        return error_result("generate_budget_strategy", exc)


def _evaluate_budget_plan(
    income: MoneyInput,
    allocations: List[Dict[str, Any]],
    essential_expenses: MoneyInput = "0",
    debt_obligations: MoneyInput = "0",
    savings_commitments: MoneyInput = "0",
) -> Dict[str, Any]:
    try:
        result = _engine_evaluate_budget_plan(
            income=parse_money(income, "income"),
            allocations=allocations,
            essential_expenses=parse_money(essential_expenses, "essential_expenses"),
            debt_obligations=parse_money(debt_obligations, "debt_obligations"),
            savings_commitments=parse_money(savings_commitments, "savings_commitments"),
        )
        return ok_result("evaluate_budget_plan", result)
    except (ValueError, TypeError) as exc:
        return error_result("evaluate_budget_plan", exc)


# ---------------------------------------------------------------------------
# Tool registration
# ---------------------------------------------------------------------------

get_budget_summary = StructuredTool.from_function(
    func=_get_budget_summary,
    name="get_budget_summary",
    description="Generate a consolidated budget summary including utilization, health, and alerts.",
    args_schema=BudgetSummaryInput,
)

check_budget_health = StructuredTool.from_function(
    func=_check_budget_health,
    name="check_budget_health",
    description="Evaluate budget health status (on_track, caution, critical, exceeded) from allocated and spent amounts.",
    args_schema=BudgetHealthInput,
)

calculate_safe_to_spend = StructuredTool.from_function(
    func=_calculate_safe_to_spend,
    name="calculate_safe_to_spend",
    description="Calculate remaining safe-to-spend capacity after fixed expenses, debt, savings, and spending.",
    args_schema=SafeToSpendInput,
)

generate_budget_strategy = StructuredTool.from_function(
    func=_generate_budget_strategy,
    name="generate_budget_strategy",
    description="Generate a budget plan using 50_30_20, zero_based, pay_yourself_first, envelope, or priority strategy.",
    args_schema=BudgetStrategyInput,
)

evaluate_budget_plan = StructuredTool.from_function(
    func=_evaluate_budget_plan,
    name="evaluate_budget_plan",
    description="Evaluate whether a proposed budget plan is financially feasible.",
    args_schema=EvaluateBudgetPlanInput,
)

BUDGET_TOOLS: List[StructuredTool] = [
    get_budget_summary,
    check_budget_health,
    calculate_safe_to_spend,
    generate_budget_strategy,
    evaluate_budget_plan,
]


def get_budget_tools() -> List[StructuredTool]:
    """Return all budget StructuredTool instances."""
    return list(BUDGET_TOOLS)
