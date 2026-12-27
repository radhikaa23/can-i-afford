"""
Budget Engine for TaskPilot Finance AI.

Deterministic financial business-logic module for budget calculations,
financial analysis, and budgeting strategy generation. All monetary
calculations use Python's Decimal type. No floats, no database access,
no API calls, no LLM dependencies.

This module is designed to be consumed by app/tools/budget_tools.py and
the multi-agent system (Coordinator, Goal Planner, Spending Watch,
Purchase Advisor).
"""

from __future__ import annotations

from datetime import datetime, date, timezone
from decimal import Decimal
from typing import TypedDict, Union, Optional, Literal, List, Dict, Any

from app.finance.calculations import (
    _to_decimal,
    _require_non_negative,
    _require_positive,
    _round_money,
    add_money,
    subtract_money,
)


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------

Numeric = Union[Decimal, str, int]


class BudgetVarianceResult(TypedDict):
    variance_amount: Decimal      # allocated - spent (positive = under budget)
    variance_pct: Decimal         # variance as percentage of allocated
    status: Literal["under", "over", "on_track"]


class IncomeAllocationResult(TypedDict):
    essential: Decimal
    essential_pct: Decimal
    debt: Decimal
    debt_pct: Decimal
    savings: Decimal
    savings_pct: Decimal
    wants: Decimal
    wants_pct: Decimal
    other: Decimal
    other_pct: Decimal
    total_allocated: Decimal
    remaining: Decimal


class BudgetHealthResult(TypedDict):
    status: Literal["on_track", "caution", "critical", "exceeded"]
    utilization_pct: Decimal
    thresholds_used: Dict[str, Decimal]


class SafeToSpendResult(TypedDict):
    monthly_income: Decimal
    fixed_expenses: Decimal
    debt_payments: Decimal
    savings_commitments: Decimal
    actual_spending: Decimal
    budget_allocations_total: Decimal
    remaining_capacity: Decimal
    breakdown: Dict[str, Decimal]


class BudgetAlert(TypedDict):
    alert_id: str
    alert_type: Literal[
        "approaching_limit",
        "overspending",
        "category_exhausted",
        "allocation_exceeds_income",
        "insufficient_capacity",
    ]
    severity: Literal["info", "warning", "critical"]
    category: Optional[str]
    message: str
    amount: Optional[Decimal]
    threshold: Optional[Decimal]
    created_at: str


class BudgetSummary(TypedDict):
    monthly_income: str
    total_allocated_budget: str
    total_actual_spending: str
    remaining_budget: str
    budget_utilization: str
    income_allocation: Dict[str, Any]
    budget_health: Dict[str, Any]
    alerts: List[BudgetAlert]
    observations: List[str]


class AllocationResult(TypedDict):
    category: str
    amount: Decimal
    percentage: Decimal


class StrategyResult(TypedDict):
    strategy_name: str
    allocations: List[AllocationResult]
    total_allocated: Decimal
    remaining: Decimal
    warnings: List[str]
    feasible: bool


class BudgetPlanEvaluation(TypedDict):
    feasible: bool
    total_allocations: Decimal
    available_income: Decimal
    unallocated_amount: Optional[Decimal]
    deficit: Optional[Decimal]
    errors: List[str]
    warnings: List[str]


class PlanComparisonResult(TypedDict):
    strategies: List[Dict[str, Any]]
    comparison_metrics: List[str]
    recommendations: List[str]


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DEFAULT_HEALTH_THRESHOLDS = {
    "on_track_max": Decimal("70"),
    "caution_max": Decimal("90"),
    "critical_max": Decimal("100"),
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _non_negative_decimal(value: Numeric, field_name: str = "value") -> Decimal:
    """Convert value to Decimal and ensure it is non-negative."""
    return _require_non_negative(_to_decimal(value, field_name), field_name)


def _positive_decimal(value: Numeric, field_name: str = "value") -> Decimal:
    """Convert value to Decimal and ensure it is strictly positive."""
    return _require_positive(_to_decimal(value, field_name), field_name)


def _pct_of(part: Decimal, whole: Decimal) -> Decimal:
    """Calculate (part / whole) * 100 rounded to 4 decimal places."""
    if whole == 0:
        return Decimal("0.0000")
    return _round_money((part / whole) * Decimal("100"), decimal_places=4)


def _sum_category_items(
    items: Optional[List[Dict[str, Any]]],
    amount_key: str = "amount",
    expenses_only: bool = False,
) -> tuple[Decimal, Dict[str, Decimal]]:
    """Sum amounts and group totals by category with non-negative validation."""
    total = Decimal("0.00")
    by_category: Dict[str, Decimal] = {}
    if not items:
        return total, by_category

    for item in items:
        if expenses_only and item.get("transaction_type", "expense") != "expense":
            continue
        amt = _non_negative_decimal(item.get(amount_key, "0"), amount_key)
        total = add_money(total, amt)
        cat = item.get("category", "uncategorized")
        by_category[cat] = add_money(by_category.get(cat, Decimal("0")), amt)

    return total, by_category

def _parse_iso_date(value: str) -> date:
    """Parse an ISO-8601 date string into a date object."""
    return datetime.strptime(value.strip(), "%Y-%m-%d").date()


def _matches_period(
    transaction_date: str,
    period: Optional[str],
    period_start: Optional[str] = None,
    period_end: Optional[str] = None,
) -> bool:
    """Check whether a transaction date falls within the given period.

    period can be:
      - None: match all
      - "YYYY-MM": match that calendar month
      - with period_start/period_end: match that date range
    """
    if period is None and period_start is None and period_end is None:
        return True

    if bool(period_start) != bool(period_end):
        raise ValueError(
            "Both period_start and period_end must be provided together."
        )

    if not transaction_date or not str(transaction_date).strip():
        return False

    txn_date = _parse_iso_date(transaction_date)

    if period_start and period_end:
        start = _parse_iso_date(period_start)
        end = _parse_iso_date(period_end)
        if start > end:
            raise ValueError(
                f"period_start ({period_start}) must not be after period_end ({period_end})."
            )
        return start <= txn_date <= end

    if period:
        parts = period.strip().split("-")
        if len(parts) != 2:
            raise ValueError(
                f"period must be in 'YYYY-MM' format, got {period!r}."
            )
        try:
            year = int(parts[0])
            month = int(parts[1])
        except ValueError as exc:
            raise ValueError(
                f"period must be in 'YYYY-MM' format, got {period!r}."
            ) from exc
        if not (1 <= month <= 12):
            raise ValueError(
                f"period month must be between 1 and 12, got {month}."
            )
        return txn_date.year == year and txn_date.month == month

    return True


def _now_iso() -> str:
    """Return current UTC timestamp as ISO-8601 string."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _unique_alert_key(alert_type: str, category: Optional[str]) -> tuple:
    """Generate a deduplication key for alerts."""
    return (alert_type, category or "")


# ---------------------------------------------------------------------------
# Group A: Core Budget Calculations
# ---------------------------------------------------------------------------

def calculate_total_budget(budgets: List[Dict[str, Any]]) -> Decimal:
    """Calculate the sum of allocated budgets across categories.

    Args:
        budgets: List of budget dicts, each with a 'budget_amount' key
                 (Decimal-compatible string).

    Returns:
        Total allocated budget as Decimal, quantized to 2 decimal places.
        Returns Decimal("0.00") for empty lists.
    """
    total, _ = _sum_category_items(budgets, amount_key="budget_amount")
    return total


def calculate_total_spending(
    expenses: List[Dict[str, Any]],
    period: Optional[str] = None,
    period_start: Optional[str] = None,
    period_end: Optional[str] = None,
) -> Decimal:
    """Calculate total expenses for a specified period.

    Only transactions with transaction_type="expense" are included.
    Income transactions are excluded.

    Args:
        expenses: List of expense dicts with 'transaction_type', 'amount',
                  and 'transaction_date' keys.
        period: Optional "YYYY-MM" string to filter by calendar month.
        period_start: Optional start date (ISO-8601) for custom range.
        period_end: Optional end date (ISO-8601) for custom range.

    Returns:
        Total spending as Decimal, quantized to 2 decimal places.
        Returns Decimal("0.00") for empty lists or no matching expenses.
    """
    if not expenses:
        return Decimal("0.00")

    amounts = []
    for e in expenses:
        txn_type = e.get("transaction_type", "expense")
        if txn_type != "expense":
            continue

        txn_date = e.get("transaction_date", "")
        if not _matches_period(txn_date, period, period_start, period_end):
            continue

        amount = _to_decimal(e.get("amount", "0"), "amount")
        _require_non_negative(amount, "amount")
        amounts.append(amount)

    if not amounts:
        return Decimal("0.00")

    return add_money(*amounts)


def calculate_budget_utilization(
    allocated: Numeric,
    spent: Numeric,
) -> Decimal:
    """Calculate the percentage of budget consumed.

    Formula: (spent / allocated) * 100

    Args:
        allocated: Allocated budget amount.
        spent: Actual spending amount.

    Returns:
        Utilization percentage as Decimal (4 decimal places).
        Returns Decimal("0.0000") if allocated is zero.
    """
    allocated_d = _non_negative_decimal(allocated, "allocated")
    spent_d = _non_negative_decimal(spent, "spent")

    return _pct_of(spent_d, allocated_d)


def calculate_remaining_budget(
    allocated: Numeric,
    spent: Numeric,
) -> Decimal:
    """Calculate remaining budget after actual spending.

    Formula: allocated - spent

    Args:
        allocated: Allocated budget amount.
        spent: Actual spending amount.

    Returns:
        Remaining budget as Decimal. Can be negative if spending exceeds
        allocation. Quantized to 2 decimal places.
    """
    allocated_d = _non_negative_decimal(allocated, "allocated")
    spent_d = _non_negative_decimal(spent, "spent")

    return subtract_money(allocated_d, spent_d)


def calculate_budget_variance(
    allocated: Numeric,
    spent: Numeric,
) -> BudgetVarianceResult:
    """Compare allocated budget against actual spending.

    Formula: variance = allocated - spent
    - Positive variance: spending is under budget
    - Negative variance: spending is over budget
    - Zero variance: spending is exactly on budget

    Args:
        allocated: Allocated budget amount.
        spent: Actual spending amount.

    Returns:
        BudgetVarianceResult with variance_amount, variance_pct, and status.
    """
    allocated_d = _non_negative_decimal(allocated, "allocated")
    spent_d = _non_negative_decimal(spent, "spent")

    variance_amount = subtract_money(allocated_d, spent_d)

    if allocated_d == 0:
        variance_pct = Decimal("0.0000")
        status = "over" if spent_d > 0 else "on_track"
    else:
        variance_pct = _pct_of(variance_amount, allocated_d)
        if variance_amount > 0:
            status = "under"
        elif variance_amount < 0:
            status = "over"
        else:
            status = "on_track"

    return BudgetVarianceResult(
        variance_amount=_round_money(variance_amount),
        variance_pct=variance_pct,
        status=status,
    )


# ---------------------------------------------------------------------------
# Group B: Financial Analysis and Business Rules
# ---------------------------------------------------------------------------

def calculate_income_allocation(
    income: Numeric,
    essential: Numeric = Decimal("0"),
    debt: Numeric = Decimal("0"),
    savings: Numeric = Decimal("0"),
    wants: Numeric = Decimal("0"),
    other: Numeric = Decimal("0"),
) -> IncomeAllocationResult:
    """Analyse how monthly income is distributed across categories.

    Categories: essential expenses, debt payments, savings, wants/discretionary,
    and other. Each category receives an amount and a percentage of income.
    Percentages may not sum to 100% if categories overlap or don't cover all
    income — callers should ensure categories are mutually exclusive to avoid
    double-counting.

    Args:
        income: Total monthly income.
        essential: Essential expenses amount.
        debt: Debt payments amount.
        savings: Savings amount.
        wants: Wants/discretionary spending amount.
        other: Other allocations amount.

    Returns:
        IncomeAllocationResult with amounts and percentages per category.
    """
    income_d = _positive_decimal(income, "income")
    essential_d = _non_negative_decimal(essential, "essential")
    debt_d = _non_negative_decimal(debt, "debt")
    savings_d = _non_negative_decimal(savings, "savings")
    wants_d = _non_negative_decimal(wants, "wants")
    other_d = _non_negative_decimal(other, "other")

    total_allocated = add_money(
        essential_d, debt_d, savings_d, wants_d, other_d
    )
    remaining = subtract_money(income_d, total_allocated)

    return IncomeAllocationResult(
        essential=_round_money(essential_d),
        essential_pct=_pct_of(essential_d, income_d),
        debt=_round_money(debt_d),
        debt_pct=_pct_of(debt_d, income_d),
        savings=_round_money(savings_d),
        savings_pct=_pct_of(savings_d, income_d),
        wants=_round_money(wants_d),
        wants_pct=_pct_of(wants_d, income_d),
        other=_round_money(other_d),
        other_pct=_pct_of(other_d, income_d),
        total_allocated=_round_money(total_allocated),
        remaining=_round_money(remaining),
    )


def evaluate_budget_health(
    utilization_pct: Numeric,
    thresholds: Optional[Dict[str, Numeric]] = None,
) -> BudgetHealthResult:
    """Classify budget utilisation using configurable thresholds.

    Default thresholds:
      - Below 70%: on_track
      - 70% to below 90%: caution
      - 90% to below 100%: critical
      - 100% or above: exceeded

    These are application defaults, not universal financial standards.

    Args:
        utilization_pct: Budget utilization percentage.
        thresholds: Optional dict with keys 'on_track_max', 'caution_max',
                    'critical_max'. Must be in ascending order.

    Returns:
        BudgetHealthResult with status, utilization_pct, and thresholds_used.
    """
    util_d = _non_negative_decimal(utilization_pct, "utilization_pct")

    if thresholds is None:
        thresh = DEFAULT_HEALTH_THRESHOLDS.copy()
    else:
        thresh = {
            key: _non_negative_decimal(thresholds.get(key, default), key)
            for key, default in DEFAULT_HEALTH_THRESHOLDS.items()
        }

        if not (thresh["on_track_max"] < thresh["caution_max"] < thresh["critical_max"]):
            raise ValueError(
                "Thresholds must be in ascending order: "
                "on_track_max < caution_max < critical_max"
            )

    if util_d < thresh["on_track_max"]:
        status: Literal["on_track", "caution", "critical", "exceeded"] = "on_track"
    elif util_d < thresh["caution_max"]:
        status = "caution"
    elif util_d < thresh["critical_max"]:
        status = "critical"
    else:
        status = "exceeded"

    return BudgetHealthResult(
        status=status,
        utilization_pct=_round_money(util_d, decimal_places=4),
        thresholds_used=thresh,
    )


def calculate_safe_to_spend(
    income: Numeric,
    fixed_expenses: Numeric = Decimal("0"),
    debt_payments: Numeric = Decimal("0"),
    savings_commitments: Numeric = Decimal("0"),
    actual_spending: Numeric = Decimal("0"),
    budget_allocations: Optional[List[Dict[str, Any]]] = None,
) -> SafeToSpendResult:
    """Calculate remaining spending capacity after commitments.

    Formula:
      remaining_capacity = income
                           - fixed_expenses
                           - debt_payments
                           - savings_commitments
                           - actual_spending
                           - budget_allocations_total (if provided)

    Double-counting is avoided by treating actual_spending and
    budget_allocations as alternative views of planned spending — callers
    should pass the one that represents committed-but-not-yet-spent amounts
    without duplicating what's already in actual_spending.

    Args:
        income: Monthly income.
        fixed_expenses: Fixed/essential expenses.
        debt_payments: Debt obligations.
        savings_commitments: Planned savings.
        actual_spending: Actual spending to date.
        budget_allocations: Optional list of category budget allocations.

    Returns:
        SafeToSpendResult with remaining capacity and calculation breakdown.
    """
    income_d = _positive_decimal(income, "income")
    fixed_d = _non_negative_decimal(fixed_expenses, "fixed_expenses")
    debt_d = _non_negative_decimal(debt_payments, "debt_payments")
    savings_d = _non_negative_decimal(savings_commitments, "savings_commitments")
    actual_d = _non_negative_decimal(actual_spending, "actual_spending")

    allocations_total = calculate_total_budget(budget_allocations or [])

    remaining_capacity = subtract_money(
        income_d,
        fixed_d,
        debt_d,
        savings_d,
        actual_d,
        allocations_total,
    )

    return SafeToSpendResult(
        monthly_income=_round_money(income_d),
        fixed_expenses=_round_money(fixed_d),
        debt_payments=_round_money(debt_d),
        savings_commitments=_round_money(savings_d),
        actual_spending=_round_money(actual_d),
        budget_allocations_total=_round_money(allocations_total),
        remaining_capacity=_round_money(remaining_capacity),
        breakdown={
            "income": _round_money(income_d),
            "fixed_expenses": _round_money(fixed_d),
            "debt_payments": _round_money(debt_d),
            "savings_commitments": _round_money(savings_d),
            "actual_spending": _round_money(actual_d),
            "budget_allocations": _round_money(allocations_total),
            "remaining_capacity": _round_money(remaining_capacity),
        },
    )


def generate_budget_alerts(
    profile: Optional[Dict[str, Any]] = None,
    budgets: Optional[List[Dict[str, Any]]] = None,
    expenses: Optional[List[Dict[str, Any]]] = None,
    spending_analysis: Optional[Dict[str, Any]] = None,
) -> List[BudgetAlert]:
    """Generate structured alerts for budget conditions.

    Alert types:
      - approaching_limit: utilization >= 80% but < 100%
      - overspending: utilization >= 100%
      - category_exhausted: remaining budget <= 0
      - allocation_exceeds_income: total budget > monthly income
      - insufficient_capacity: safe_to_spend <= 0

    Duplicate alerts for the same (alert_type, category) are suppressed.

    Args:
        profile: User profile dict with 'monthly_income' and 'currency'.
        budgets: List of budget dicts with 'category', 'budget_amount',
                 'period', 'start_date', 'end_date'.
        expenses: List of expense dicts.
        spending_analysis: Optional pre-computed spending analysis.

    Returns:
        List of BudgetAlert dicts, sorted by severity.
    """
    alerts: List[BudgetAlert] = []
    seen_keys: set = set()

    def _emit_alert(
        alert_type: Literal[
            "approaching_limit",
            "overspending",
            "category_exhausted",
            "allocation_exceeds_income",
            "insufficient_capacity",
        ],
        severity: Literal["info", "warning", "critical"],
        category: Optional[str],
        message: str,
        amount: Optional[Decimal],
        threshold: Optional[Decimal],
    ) -> None:
        key = _unique_alert_key(alert_type, category)
        if key in seen_keys:
            return
        seen_keys.add(key)
        alerts.append(BudgetAlert(
            alert_id=f"alert-{len(alerts) + 1:03d}",
            alert_type=alert_type,
            severity=severity,
            category=category,
            message=message,
            amount=amount,
            threshold=threshold,
            created_at=_now_iso(),
        ))

    monthly_income = Decimal("0")
    currency = "INR"
    if profile:
        monthly_income = _non_negative_decimal(
            profile.get("monthly_income", "0"), "monthly_income"
        )
        currency = profile.get("currency", "INR")

    total_budget, category_budgets = _sum_category_items(
        budgets, amount_key="budget_amount"
    )
    _, category_spent = _sum_category_items(
        expenses, amount_key="amount", expenses_only=True
    )

    # Alert: allocation exceeds income
    if monthly_income > 0 and total_budget > monthly_income:
        _emit_alert(
            "allocation_exceeds_income",
            "critical",
            None,
            (
                f"Total budget allocations ({currency} {total_budget}) exceed "
                f"monthly income ({currency} {monthly_income})."
            ),
            total_budget,
            monthly_income,
        )

    # Per-category alerts
    for cat in sorted(set(category_budgets) | set(category_spent)):
        cat_budget = category_budgets.get(cat, Decimal("0"))
        cat_spent = category_spent.get(cat, Decimal("0"))

        if cat_budget > 0:
            util_pct = calculate_budget_utilization(cat_budget, cat_spent)
            remaining = subtract_money(cat_budget, cat_spent)

            if remaining == 0:
                _emit_alert(
                    "category_exhausted",
                    "critical",
                    cat,
                    (
                        f"Budget for '{cat}' is exhausted "
                        f"({currency} {cat_spent} of {currency} {cat_budget})."
                    ),
                    cat_spent,
                    cat_budget,
                )
            elif Decimal("80") <= util_pct < Decimal("100"):
                _emit_alert(
                    "approaching_limit",
                    "warning",
                    cat,
                    (
                        f"Budget for '{cat}' is {util_pct}% utilized "
                        f"({currency} {cat_spent} of {currency} {cat_budget})."
                    ),
                    cat_spent,
                    cat_budget,
                )

            if cat_spent > cat_budget:
                _emit_alert(
                    "overspending",
                    "critical",
                    cat,
                    (
                        f"Budget for '{cat}' is exceeded by "
                        f"{currency} {subtract_money(cat_spent, cat_budget)} "
                        f"({currency} {cat_spent} of {currency} {cat_budget})."
                    ),
                    cat_spent,
                    cat_budget,
                )

    # Overall insufficient safe-to-spend capacity (avoid double-counting budgets & spending)
    if monthly_income > 0:
        committed_total = Decimal("0")
        for cat in set(category_budgets) | set(category_spent):
            committed_total = add_money(
                committed_total,
                max(category_budgets.get(cat, Decimal("0")), category_spent.get(cat, Decimal("0"))),
            )

        safe_to_spend = calculate_safe_to_spend(
            income=monthly_income,
            actual_spending=committed_total,
        )
        if safe_to_spend["remaining_capacity"] <= 0:
            _emit_alert(
                "insufficient_capacity",
                "critical",
                None,
                (
                    f"No remaining spending capacity after commitments "
                    f"({currency} {safe_to_spend['remaining_capacity']})."
                ),
                safe_to_spend["remaining_capacity"],
                Decimal("0"),
            )

    # Sort by severity: critical > warning > info
    severity_order = {"critical": 0, "warning": 1, "info": 2}
    alerts.sort(key=lambda a: severity_order.get(a["severity"], 99))

    return alerts


def generate_budget_summary(
    monthly_income: Numeric,
    budgets: List[Dict[str, Any]],
    expenses: List[Dict[str, Any]],
    currency: str = "INR",
    essential_expenses: Optional[Numeric] = None,
    debt_payments: Optional[Numeric] = None,
    savings: Optional[Numeric] = None,
    wants: Optional[Numeric] = None,
    other: Optional[Numeric] = None,
    period: Optional[str] = None,
    period_start: Optional[str] = None,
    period_end: Optional[str] = None,
) -> BudgetSummary:
    """Combine financial information into a consolidated budget summary.

    Returns structured data suitable for dashboards and AI agents.

    Args:
        monthly_income: User's monthly income.
        budgets: List of category budget allocations.
        expenses: List of expense transactions.
        currency: Currency code (default INR).
        essential_expenses: Optional essential expenses amount.
        debt_payments: Optional debt payments amount.
        savings: Optional savings amount.
        wants: Optional wants/discretionary amount.
        other: Optional other allocations amount.
        period: Optional "YYYY-MM" string to filter expenses by calendar month.
        period_start: Optional start date (ISO-8601) for custom range.
        period_end: Optional end date (ISO-8601) for custom range.

    Returns:
        BudgetSummary with income, spending, utilization, health, alerts,
        and observations.
    """
    income_d = _require_positive(_to_decimal(monthly_income), "monthly_income")

    total_allocated = calculate_total_budget(budgets)
    total_spent = calculate_total_spending(
        expenses,
        period=period,
        period_start=period_start,
        period_end=period_end,
    )
    remaining_budget = calculate_remaining_budget(total_allocated, total_spent)
    utilization_pct = calculate_budget_utilization(total_allocated, total_spent)

    health = evaluate_budget_health(utilization_pct)

    # Income allocation
    income_allocation = calculate_income_allocation(
        income=income_d,
        essential=_to_decimal(essential_expenses or "0"),
        debt=_to_decimal(debt_payments or "0"),
        savings=_to_decimal(savings or "0"),
        wants=_to_decimal(wants or "0"),
        other=_to_decimal(other or "0"),
    )

    alerts = generate_budget_alerts(
        profile={"monthly_income": str(income_d), "currency": currency},
        budgets=budgets,
        expenses=expenses,
    )

    observations: List[str] = []

    if total_allocated > income_d:
        observations.append(
            f"Total budget allocations ({currency} {total_allocated}) exceed "
            f"monthly income ({currency} {income_d})."
        )
    elif total_allocated == income_d:
        observations.append(
            "Budget allocations equal monthly income — no buffer remaining."
        )
    else:
        observations.append(
            f"Budget allocations ({currency} {total_allocated}) are within "
            f"monthly income ({currency} {income_d})."
        )

    if remaining_budget < 0:
        observations.append(
            f"Spending exceeds budget by {currency} {subtract_money(total_spent, total_allocated)}."
        )
    elif utilization_pct >= Decimal("90"):
        observations.append(
            f"Budget utilization is high at {utilization_pct}%."
        )
    elif utilization_pct >= Decimal("70"):
        observations.append(
            f"Budget utilization is moderate at {utilization_pct}%."
        )
    else:
        observations.append(
            f"Budget utilization is healthy at {utilization_pct}%."
        )

    if not alerts:
        observations.append("No budget alerts at this time.")

    return BudgetSummary(
        monthly_income=str(_round_money(income_d)),
        total_allocated_budget=str(_round_money(total_allocated)),
        total_actual_spending=str(_round_money(total_spent)),
        remaining_budget=str(_round_money(remaining_budget)),
        budget_utilization=str(_round_money(utilization_pct, decimal_places=4)),
        income_allocation={k: str(v) for k, v in income_allocation.items()},
        budget_health={
            "status": health["status"],
            "utilization_pct": str(health["utilization_pct"]),
            "thresholds_used": {
                k: str(v) for k, v in health["thresholds_used"].items()
            },
        },
        alerts=alerts,
        observations=observations,
    )


# ---------------------------------------------------------------------------
# Group C: Budget Planning Strategies
# ---------------------------------------------------------------------------

def generate_50_30_20_budget(
    monthly_income: Numeric,
    needs_pct: Numeric = Decimal("50"),
    wants_pct: Numeric = Decimal("30"),
    savings_pct: Numeric = Decimal("20"),
    existing_commitments: Optional[List[Dict[str, Any]]] = None,
) -> StrategyResult:
    """Create a budget using the 50-30-20 rule (needs/wants/savings).

    Args:
        monthly_income: Total monthly income.
        needs_pct: Percentage for needs (default 50).
        wants_pct: Percentage for wants (default 30).
        savings_pct: Percentage for savings (default 20).
        existing_commitments: Optional list of existing financial commitments
            with 'category' and 'amount' keys.

    Returns:
        StrategyResult with proposed allocations, feasibility warnings.
    """
    income_d = _positive_decimal(monthly_income, "monthly_income")
    needs_pct_d = _non_negative_decimal(needs_pct, "needs_pct")
    wants_pct_d = _non_negative_decimal(wants_pct, "wants_pct")
    savings_pct_d = _non_negative_decimal(savings_pct, "savings_pct")

    total_pct = needs_pct_d + wants_pct_d + savings_pct_d
    if total_pct != Decimal("100"):
        raise ValueError(
            f"Percentages must sum to 100%, got {total_pct}%"
        )

    commitments_total, _ = _sum_category_items(existing_commitments, amount_key="amount")

    allocations: List[AllocationResult] = []

    needs_amount = _round_money((income_d * needs_pct_d) / Decimal("100"))
    wants_amount = _round_money((income_d * wants_pct_d) / Decimal("100"))
    savings_amount = _round_money((income_d * savings_pct_d) / Decimal("100"))

    allocations.append(AllocationResult(
        category="Needs",
        amount=needs_amount,
        percentage=_round_money(needs_pct_d, decimal_places=4),
    ))
    allocations.append(AllocationResult(
        category="Wants",
        amount=wants_amount,
        percentage=_round_money(wants_pct_d, decimal_places=4),
    ))
    allocations.append(AllocationResult(
        category="Savings",
        amount=savings_amount,
        percentage=_round_money(savings_pct_d, decimal_places=4),
    ))

    total_allocated = add_money(needs_amount, wants_amount, savings_amount)
    remaining = subtract_money(income_d, total_allocated)

    warnings: List[str] = []

    if existing_commitments and commitments_total > needs_amount:
        warnings.append(
            f"Existing commitments ({commitments_total}) exceed the needs "
            f"allocation ({needs_amount}). Consider adjusting percentages."
        )

    if remaining < 0:
        warnings.append("Allocations exceed available income.")

    feasible = remaining >= 0 and not (
        existing_commitments and commitments_total > needs_amount
    )

    return StrategyResult(
        strategy_name="50-30-20 Budget",
        allocations=allocations,
        total_allocated=_round_money(total_allocated),
        remaining=_round_money(remaining),
        warnings=warnings,
        feasible=feasible,
    )


def generate_zero_based_budget(
    income: Numeric,
    category_allocations: List[Dict[str, Any]],
) -> StrategyResult:
    """Create a zero-based budget where every rupee is assigned.

    Args:
        income: Total monthly income.
        category_allocations: List of dicts with 'category' and 'amount' keys.

    Returns:
        StrategyResult with allocations and zero-balance reconciliation.
    """
    income_d = _positive_decimal(income, "income")

    allocations: List[AllocationResult] = []
    total_allocated = Decimal("0")

    for ca in category_allocations:
        cat = ca.get("category", "uncategorized")
        amt = _non_negative_decimal(ca.get("amount", "0"), f"amount for {cat}")
        allocations.append(AllocationResult(
            category=cat,
            amount=_round_money(amt),
            percentage=_pct_of(amt, income_d),
        ))
        total_allocated = add_money(total_allocated, amt)

    remaining = subtract_money(income_d, total_allocated)

    warnings: List[str] = []
    if remaining > 0:
        warnings.append(
            f"Unallocated amount: {remaining}. Assign every rupee to a category."
        )
    elif remaining < 0:
        warnings.append(
            f"Overallocated by {subtract_money(total_allocated, income_d)}. "
            f"Reductions needed."
        )

    feasible = remaining == 0

    return StrategyResult(
        strategy_name="Zero-Based Budget",
        allocations=allocations,
        total_allocated=_round_money(total_allocated),
        remaining=_round_money(remaining),
        warnings=warnings,
        feasible=feasible,
    )


def generate_pay_yourself_first_budget(
    income: Numeric,
    savings_target_or_pct: Numeric,
    essential_expenses: Numeric,
    debt_obligations: Numeric,
    is_percentage: bool = False,
) -> StrategyResult:
    """Create a budget that prioritises savings before discretionary spending.

    Args:
        income: Total monthly income.
        savings_target_or_pct: Savings target amount, or percentage if
            is_percentage=True.
        essential_expenses: Essential expenses amount.
        debt_obligations: Debt obligations amount.
        is_percentage: Whether savings_target_or_pct is a percentage.

    Returns:
        StrategyResult with savings prioritised, discretionary remainder,
        and feasibility warnings.
    """
    income_d = _positive_decimal(income, "income")
    essential_d = _non_negative_decimal(essential_expenses, "essential_expenses")
    debt_d = _non_negative_decimal(debt_obligations, "debt_obligations")
    savings_input = _non_negative_decimal(savings_target_or_pct, "savings_target_or_pct")

    if is_percentage:
        if savings_input > Decimal("100"):
            raise ValueError("Savings percentage cannot exceed 100%.")
        savings_amount = _round_money((income_d * savings_input) / Decimal("100"))
    else:
        savings_amount = _round_money(savings_input)

    commitments = add_money(essential_d, debt_d, savings_amount)
    discretionary = subtract_money(income_d, commitments)

    warnings: List[str] = []

    if discretionary < 0:
        warnings.append(
            f"Savings target plus commitments ({commitments}) exceed income "
            f"({income_d}). Reduce savings target or commitments."
        )

    if essential_d + debt_d > income_d:
        warnings.append(
            "Essential expenses and debt obligations exceed income before "
            "savings — budget is infeasible."
        )

    if is_percentage and savings_amount == Decimal("0") and savings_input > 0:
        warnings.append("Savings percentage results in zero savings amount.")

    feasible = discretionary >= 0 and (essential_d + debt_d) <= income_d

    allocations: List[AllocationResult] = [
        AllocationResult(
            category="Essential Expenses",
            amount=_round_money(essential_d),
            percentage=_pct_of(essential_d, income_d),
        ),
        AllocationResult(
            category="Debt Obligations",
            amount=_round_money(debt_d),
            percentage=_pct_of(debt_d, income_d),
        ),
        AllocationResult(
            category="Savings (Pay Yourself First)",
            amount=savings_amount,
            percentage=_pct_of(savings_amount, income_d),
        ),
        AllocationResult(
            category="Discretionary Spending",
            amount=_round_money(max(discretionary, Decimal("0"))),
            percentage=_pct_of(max(discretionary, Decimal("0")), income_d),
        ),
    ]

    total_allocated = add_money(essential_d, debt_d, savings_amount, max(discretionary, Decimal("0")))

    return StrategyResult(
        strategy_name="Pay Yourself First Budget",
        allocations=allocations,
        total_allocated=_round_money(total_allocated),
        remaining=_round_money(discretionary),
        warnings=warnings,
        feasible=feasible,
    )


def generate_envelope_budget(
    category_allocations: List[Dict[str, Any]],
    period: Literal["monthly", "weekly"] = "monthly",
) -> StrategyResult:
    """Create category-wise spending limits (envelope budgeting).

    Args:
        category_allocations: List of dicts with 'category' and 'amount' keys.
        period: Budget period, 'monthly' or 'weekly' (default monthly).

    Returns:
        StrategyResult with category-wise limits and remaining allocations.
    """
    if period not in ("monthly", "weekly"):
        raise ValueError(
            f"period must be 'monthly' or 'weekly', got {period!r}."
        )

    allocations: List[AllocationResult] = []
    total_allocated = Decimal("0")

    for ca in category_allocations:
        cat = ca.get("category", "uncategorized")
        amt = _require_non_negative(
            _to_decimal(ca.get("amount", "0"), "amount"), f"amount for {cat}"
        )
        allocations.append(AllocationResult(
            category=cat,
            amount=_round_money(amt),
            percentage=Decimal("0.0000"),  # percentage not meaningful without income
        ))
        total_allocated = add_money(total_allocated, amt)

    warnings: List[str] = []
    if not category_allocations:
        warnings.append("No category allocations provided.")

    return StrategyResult(
        strategy_name=f"Envelope Budget ({period})",
        allocations=allocations,
        total_allocated=_round_money(total_allocated),
        remaining=Decimal("0.00"),  # envelope budgets don't track remaining income
        warnings=warnings,
        feasible=True,
    )


def generate_priority_budget(
    income: Numeric,
    essential_expenses: Numeric,
    debt_obligations: Numeric,
    emergency_savings: Numeric,
    financial_goals: Numeric,
    discretionary: Numeric,
) -> StrategyResult:
    """Create a budget prioritising essential expenses, debt, savings, goals.

    Priority order:
      1. Essential expenses
      2. Existing debt obligations
      3. Emergency savings
      4. Financial goals
      5. Discretionary expenses

    Args:
        income: Total monthly income.
        essential_expenses: Essential expenses amount.
        debt_obligations: Debt obligations amount.
        emergency_savings: Emergency savings target.
        financial_goals: Financial goals target.
        discretionary: Discretionary expenses target.

    Returns:
        StrategyResult with priority-ordered allocations and feasibility warnings.
    """
    income_d = _positive_decimal(income, "income")
    essential_d = _non_negative_decimal(essential_expenses, "essential_expenses")
    debt_d = _non_negative_decimal(debt_obligations, "debt_obligations")
    emergency_d = _non_negative_decimal(emergency_savings, "emergency_savings")
    goals_d = _non_negative_decimal(financial_goals, "financial_goals")
    discretionary_d = _non_negative_decimal(discretionary, "discretionary")

    allocations: List[AllocationResult] = []
    remaining_income = income_d

    def _allocate(category: str, requested: Decimal) -> Decimal:
        nonlocal remaining_income
        allocated = min(requested, remaining_income)
        if allocated < 0:
            allocated = Decimal("0")
        allocations.append(AllocationResult(
            category=category,
            amount=_round_money(allocated),
            percentage=_pct_of(allocated, income_d),
        ))
        remaining_income = subtract_money(remaining_income, allocated)
        return allocated

    _allocate("Essential Expenses", essential_d)
    _allocate("Debt Obligations", debt_d)
    _allocate("Emergency Savings", emergency_d)
    _allocate("Financial Goals", goals_d)
    _allocate("Discretionary Expenses", discretionary_d)

    total_allocated = subtract_money(income_d, remaining_income)

    warnings: List[str] = []
    requested_total = add_money(essential_d, debt_d, emergency_d, goals_d, discretionary_d)

    if requested_total > income_d:
        warnings.append(
            f"Requested allocations ({requested_total}) exceed income "
            f"({income_d}). Lower-priority categories were reduced."
        )

    if essential_d > income_d:
        warnings.append(
            "Essential expenses exceed income — budget is infeasible without "
            "reducing essential commitments."
        )

    if remaining_income > 0:
        warnings.append(
            f"Unallocated amount: {remaining_income}. Consider adding to savings."
        )

    feasible = requested_total <= income_d

    return StrategyResult(
        strategy_name="Priority Budget",
        allocations=allocations,
        total_allocated=_round_money(total_allocated),
        remaining=_round_money(remaining_income),
        warnings=warnings,
        feasible=feasible,
    )


def evaluate_budget_plan(
    income: Numeric,
    allocations: List[Dict[str, Any]],
    essential_expenses: Numeric,
    debt_obligations: Numeric,
    savings_commitments: Numeric,
) -> BudgetPlanEvaluation:
    """Evaluate whether a proposed budget plan is financially feasible.

    Args:
        income: Total monthly income.
        allocations: List of dicts with 'category' and 'amount' keys.
        essential_expenses: Essential expenses amount.
        debt_obligations: Debt obligations amount.
        savings_commitments: Savings commitments amount.

    Returns:
        BudgetPlanEvaluation with feasibility status and details.
    """
    income_d = _positive_decimal(income, "income")
    essential_d = _non_negative_decimal(essential_expenses, "essential_expenses")
    debt_d = _non_negative_decimal(debt_obligations, "debt_obligations")
    savings_d = _non_negative_decimal(savings_commitments, "savings_commitments")

    errors: List[str] = []
    warnings: List[str] = []

    total_allocations = Decimal("0")
    for a in allocations:
        cat = a.get("category", "uncategorized")
        amt = _to_decimal(a.get("amount", "0"), "amount")
        if amt < 0:
            errors.append(f"Negative allocation for '{cat}': {amt}")
            amt = Decimal("0")
        total_allocations = add_money(total_allocations, amt)

    unallocated = subtract_money(income_d, total_allocations)
    deficit = None
    unallocated_amount: Optional[Decimal] = _round_money(unallocated)

    if unallocated < 0:
        deficit = subtract_money(total_allocations, income_d)
        unallocated_amount = None

    # Check essential coverage
    if essential_d > income_d:
        errors.append(
            f"Essential expenses ({essential_d}) exceed income ({income_d})."
        )

    # Check debt + savings fit
    commitments = add_money(essential_d, debt_d, savings_d)
    if commitments > income_d:
        errors.append(
            f"Total commitments ({commitments}) exceed income ({income_d})."
        )

    # Check allocations don't double-count commitments
    if total_allocations > income_d:
        warnings.append(
            f"Total allocations ({total_allocations}) exceed available income."
        )

    feasible = (
        len(errors) == 0
        and deficit is None
        and commitments <= income_d
    )

    return BudgetPlanEvaluation(
        feasible=feasible,
        total_allocations=_round_money(total_allocations),
        available_income=_round_money(income_d),
        unallocated_amount=unallocated_amount,
        deficit=_round_money(deficit) if deficit is not None else None,
        errors=errors,
        warnings=warnings,
    )


def compare_budget_plans(
    strategies: List[StrategyResult],
) -> PlanComparisonResult:
    """Compare multiple proposed budgeting strategies objectively.

    Compares essential coverage, savings allocation, debt allocation,
    discretionary spending, unallocated amount, feasibility, and warnings.

    Does not declare one strategy universally best.

    Args:
        strategies: List of StrategyResult dicts from budget strategy functions.

    Returns:
        PlanComparisonResult with per-strategy metrics and recommendations.
    """
    if not strategies:
        return PlanComparisonResult(
            strategies=[],
            comparison_metrics=[
                "essential_coverage",
                "savings_allocation",
                "debt_allocation",
                "discretionary_spending",
                "unallocated_amount",
                "feasibility",
                "warnings",
            ],
            recommendations=[
                "No strategies provided for comparison.",
            ],
        )

    strategy_summaries: List[Dict[str, Any]] = []

    for s in strategies:
        name = s.get("strategy_name", "Unknown")
        allocations = s.get("allocations", [])
        total = s.get("total_allocated", Decimal("0"))
        remaining = s.get("remaining", Decimal("0"))
        feasible = s.get("feasible", False)
        warnings = s.get("warnings", [])

        # Categorise allocations by type
        essential = Decimal("0")
        savings = Decimal("0")
        debt = Decimal("0")
        discretionary = Decimal("0")

        for a in allocations:
            cat = a.get("category", "").lower()
            amt = a.get("amount", Decimal("0"))
            if any(k in cat for k in ("essential", "need", "food", "housing", "utilities", "transport")):
                essential = add_money(essential, amt)
            elif any(k in cat for k in ("savings", "emergency", "goal")):
                savings = add_money(savings, amt)
            elif any(k in cat for k in ("debt", "loan", "credit")):
                debt = add_money(debt, amt)
            elif any(k in cat for k in ("want", "discretionary", "entertainment", "shopping")):
                discretionary = add_money(discretionary, amt)

        strategy_summaries.append({
            "strategy_name": name,
            "essential_coverage": str(_round_money(essential)),
            "savings_allocation": str(_round_money(savings)),
            "debt_allocation": str(_round_money(debt)),
            "discretionary_spending": str(_round_money(discretionary)),
            "total_allocated": str(_round_money(total)),
            "unallocated_amount": str(_round_money(remaining)),
            "feasible": feasible,
            "warnings_count": len(warnings),
            "warnings": warnings,
        })

    # Recommendations based on objective criteria
    recommendations: List[str] = []

    feasible_strategies = [s for s in strategy_summaries if s["feasible"]]
    if feasible_strategies:
        recommendations.append(
            f"{len(feasible_strategies)} of {len(strategy_summaries)} strategies are feasible."
        )
        # Find highest savings among feasible
        best_savings = max(
            feasible_strategies,
            key=lambda s: Decimal(s["savings_allocation"]),
        )
        recommendations.append(
            f"'{best_savings['strategy_name']}' has the highest savings allocation "
            f"among feasible strategies ({best_savings['savings_allocation']})."
        )
    else:
        recommendations.append(
            "No strategies are fully feasible. Review income or reduce allocations."
        )

    # Check for strategies with warnings
    warning_strategies = [s for s in strategy_summaries if s["warnings_count"] > 0]
    if warning_strategies:
        recommendations.append(
            f"{len(warning_strategies)} strategies have warnings requiring attention."
        )

    return PlanComparisonResult(
        strategies=strategy_summaries,
        comparison_metrics=[
            "essential_coverage",
            "savings_allocation",
            "debt_allocation",
            "discretionary_spending",
            "unallocated_amount",
            "feasibility",
            "warnings",
        ],
        recommendations=recommendations,
    )
