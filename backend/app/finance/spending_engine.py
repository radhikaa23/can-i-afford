"""
Spending Engine V1 for TaskPilot Finance AI.

Deterministic financial business-logic module for spending calculations,
analysis, budget comparison, and insights. All monetary calculations use
Python's Decimal type. No floats, no database access, no API calls,
no LLM dependencies.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date, datetime
from typing import TypedDict, Union, Optional, List, Dict, Any, Literal

from decimal import Decimal  # noqa: E402

from app.finance.calculations import (
    _to_decimal,
    _require_non_negative,
    _round_money,
    add_money,
    subtract_money,
    calculate_percentage,
)

from app.finance.budget_engine import (
    _sum_category_items,
    _matches_period,
    calculate_budget_utilization,
)


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------

Numeric = Union[Decimal, str, int]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _filter_expenses_by_period(
    expenses: List[Dict[str, Any]],
    period: Optional[str] = None,
    period_start: Optional[str] = None,
    period_end: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return expense-type transactions matching the period/date range."""
    if not expenses:
        return []

    result = []
    for e in expenses:
        if e.get("transaction_type", "expense") != "expense":
            continue
        txn_date = e.get("transaction_date", "")
        if not _matches_period(txn_date, period, period_start, period_end):
            continue
        result.append(e)
    return result


def _days_in_period(
    period: Optional[str] = None,
    period_start: Optional[str] = None,
    period_end: Optional[str] = None,
) -> int:
    """Return the number of days in the given period."""
    if period_start and period_end:
        from app.finance.budget_engine import _parse_iso_date
        start = _parse_iso_date(period_start)
        end = _parse_iso_date(period_end)
        return (end - start).days + 1

    if period:
        parts = period.strip().split("-")
        year = int(parts[0])
        month = int(parts[1])
        return monthrange(year, month)[1]

    return 0


# ---------------------------------------------------------------------------
# Step 1: Core calculations (functions 1-3)
# ---------------------------------------------------------------------------

def calculate_total_spending(
    expenses: List[Dict[str, Any]],
    period: Optional[str] = None,
    period_start: Optional[str] = None,
    period_end: Optional[str] = None,
) -> Decimal:
    """Calculate total expenses for a selected period.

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
    filtered = _filter_expenses_by_period(expenses, period, period_start, period_end)

    if not filtered:
        return Decimal("0.00")

    amounts = []
    for e in filtered:
        amount = _to_decimal(e.get("amount", "0"), "amount")
        _require_non_negative(amount, "amount")
        amounts.append(amount)

    return add_money(*amounts)


def calculate_category_spending(
    expenses: List[Dict[str, Any]],
    period: Optional[str] = None,
    period_start: Optional[str] = None,
    period_end: Optional[str] = None,
) -> Dict[str, Decimal]:
    """Calculate total spending category-wise.

    Only transactions with transaction_type="expense" are included.

    Args:
        expenses: List of expense dicts.
        period: Optional "YYYY-MM" string to filter by calendar month.
        period_start: Optional start date (ISO-8601) for custom range.
        period_end: Optional end date (ISO-8601) for custom range.

    Returns:
        Dict mapping category name to Decimal total amount.
        Returns empty dict for empty lists or no matching expenses.
    """
    filtered = _filter_expenses_by_period(expenses, period, period_start, period_end)

    if not filtered:
        return {}

    _, by_category = _sum_category_items(
        filtered, amount_key="amount", expenses_only=True
    )

    return {cat: _round_money(amt) for cat, amt in by_category.items()}


def calculate_average_daily_spending(
    expenses: List[Dict[str, Any]],
    period: Optional[str] = None,
    period_start: Optional[str] = None,
    period_end: Optional[str] = None,
) -> Decimal:
    """Calculate average daily spending for the selected period.

    Avoids division by zero. Returns Decimal("0") if there are no days
    in the period or no matching expenses.

    Args:
        expenses: List of expense dicts.
        period: Optional "YYYY-MM" string to filter by calendar month.
        period_start: Optional start date (ISO-8601) for custom range.
        period_end: Optional end date (ISO-8601) for custom range.

    Returns:
        Average daily spending as Decimal, quantized to 2 decimal places.
    """
    total = calculate_total_spending(expenses, period, period_start, period_end)

    if total == 0:
        return Decimal("0.00")

    days = _days_in_period(period, period_start, period_end)

    if days <= 0:
        return Decimal("0.00")

    return _round_money(total / Decimal(days))


# ---------------------------------------------------------------------------
# Step 2: Spending analysis (functions 4-5)
# ---------------------------------------------------------------------------

def identify_top_spending_categories(
    expenses: List[Dict[str, Any]],
    limit: int = 5,
    period: Optional[str] = None,
    period_start: Optional[str] = None,
    period_end: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return the top N spending categories by amount.

    Only transactions with transaction_type="expense" are included.

    Args:
        expenses: List of expense dicts.
        limit: Maximum number of categories to return (default 5).
        period: Optional "YYYY-MM" string to filter by calendar month.
        period_start: Optional start date (ISO-8601) for custom range.
        period_end: Optional end date (ISO-8601) for custom range.

    Returns:
        List of dicts with keys: category, amount, percentage_of_total,
        sorted descending by amount. Returns empty list if no expenses.
    """
    category_totals = calculate_category_spending(
        expenses, period, period_start, period_end
    )

    if not category_totals:
        return []

    total_spending = add_money(*category_totals.values())

    ranked = sorted(
        category_totals.items(), key=lambda item: item[1], reverse=True
    )

    top_categories: List[Dict[str, Any]] = []
    for category, amount in ranked[:limit]:
        pct = _round_money((amount / total_spending) * Decimal("100"), decimal_places=4)
        top_categories.append({
            "category": category,
            "amount": _round_money(amount),
            "percentage_of_total": pct,
        })

    return top_categories


def analyse_spending_trends(
    current_expenses: List[Dict[str, Any]],
    previous_expenses: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Compare current-period and previous-period spending.

    Calculates absolute and percentage change, and classifies the trend.

    Args:
        current_expenses: List of expense dicts for the current period.
        previous_expenses: List of expense dicts for the previous period.

    Returns:
        Dict with keys:
            current_total (Decimal)
            previous_total (Decimal)
            absolute_change (Decimal)
            percentage_change (Decimal)
            trend (Literal["increased", "decreased", "unchanged"])
    """
    current_total = calculate_total_spending(current_expenses)
    previous_total = calculate_total_spending(previous_expenses)

    absolute_change = subtract_money(current_total, previous_total)

    if previous_total == 0:
        if current_total == 0:
            percentage_change = Decimal("0.0000")
            trend = "unchanged"
        else:
            percentage_change = Decimal("100.0000")
            trend = "increased"
    else:
        percentage_change = _round_money(
            (absolute_change / previous_total) * Decimal("100"),
            decimal_places=4,
        )
        if absolute_change > 0:
            trend = "increased"
        elif absolute_change < 0:
            trend = "decreased"
        else:
            trend = "unchanged"

    return {
        "current_total": _round_money(current_total),
        "previous_total": _round_money(previous_total),
        "absolute_change": _round_money(absolute_change),
        "percentage_change": percentage_change,
        "trend": trend,
    }


# ---------------------------------------------------------------------------
# End of Step 2
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Step 3: Budget comparison (function 6)
# ---------------------------------------------------------------------------

def evaluate_spending_against_budget(
    category_spending: Dict[str, Decimal],
    budgets: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Compare actual category spending with allocated budgets.

    Calculates remaining budget and utilization percentage per category.
    Classifies each category as under_budget, near_limit, or over_budget.

    Args:
        category_spending: Dict mapping category name to actual spent amount.
        budgets: List of budget dicts with 'category' and 'budget_amount' keys.

    Returns:
        List of dicts with keys:
            category (str)
            allocated (Decimal)
            spent (Decimal)
            remaining (Decimal)
            utilization_pct (Decimal)
            status (Literal["under_budget", "near_limit", "over_budget"])
        Returns empty list if no budgets provided.
    """
    if not budgets:
        return []

    near_limit_threshold = Decimal("80")
    results: List[Dict[str, Any]] = []

    for b in budgets:
        category = b.get("category", "uncategorized")
        allocated = _require_non_negative(
            _to_decimal(b.get("budget_amount", "0"), "budget_amount"),
            "budget_amount",
        )
        spent = _require_non_negative(
            category_spending.get(category, Decimal("0")),
            f"spending for {category}",
        )

        remaining = subtract_money(allocated, spent)
        utilization_pct = calculate_budget_utilization(allocated, spent)

        if utilization_pct >= Decimal("100"):
            status: Literal["under_budget", "near_limit", "over_budget"] = "over_budget"
        elif utilization_pct >= near_limit_threshold:
            status = "near_limit"
        else:
            status = "under_budget"

        results.append({
            "category": category,
            "allocated": _round_money(allocated),
            "spent": _round_money(spent),
            "remaining": _round_money(remaining),
            "utilization_pct": _round_money(utilization_pct, decimal_places=4),
            "status": status,
        })

    return results


# ---------------------------------------------------------------------------
# End of Step 3
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Step 4: Insights and summary (functions 7-8)
# ---------------------------------------------------------------------------

def generate_spending_insights(
    expenses: List[Dict[str, Any]],
    period: Optional[str] = None,
    period_start: Optional[str] = None,
    period_end: Optional[str] = None,
    previous_expenses: Optional[List[Dict[str, Any]]] = None,
    budgets: Optional[List[Dict[str, Any]]] = None,
    *,
    top_categories: Optional[List[Dict[str, Any]]] = None,
    trends: Optional[Dict[str, Any]] = None,
    budget_comparison: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Generate deterministic financial observations based on available data.

    No LLM calls, no invented historical data, and no unsupported financial
    recommendations. Reuses existing Spending Engine functions unless
    pre-computed results are supplied.

    Args:
        expenses: List of expense dicts for the current period.
        period: Optional "YYYY-MM" string to filter by calendar month.
        period_start: Optional start date (ISO-8601) for custom range.
        period_end: Optional end date (ISO-8601) for custom range.
        previous_expenses: Optional list of expense dicts for the previous period.
        budgets: Optional list of budget dicts for budget comparison.
        top_categories: Optional pre-computed output from
            identify_top_spending_categories().
        trends: Optional pre-computed output from analyse_spending_trends().
        budget_comparison: Optional pre-computed output from
            evaluate_spending_against_budget().

    Returns:
        List of structured insight dicts with keys:
            type (str)
            severity (Literal["info", "warning", "alert"])
            category (Optional[str])
            message (str)
            data (Dict[str, Any])
    """
    insights: List[Dict[str, Any]] = []

    resolved_top = top_categories
    if resolved_top is None:
        resolved_top = identify_top_spending_categories(
            expenses, limit=1, period=period, period_start=period_start, period_end=period_end
        )

    if resolved_top:
        highest = resolved_top[0]
        category = highest["category"]
        amount = highest["amount"]
        pct = highest["percentage_of_total"]
        insights.append({
            "type": "top_category",
            "severity": "info",
            "category": category,
            "message": (
                f"Highest spending category is '{category}' at {amount} "
                f"({pct}% of total spending)."
            ),
            "data": {
                "amount": amount,
                "percentage_of_total": pct,
            },
        })

    resolved_trends = trends
    if resolved_trends is None and previous_expenses is not None:
        current_filtered = _filter_expenses_by_period(
            expenses, period, period_start, period_end
        )
        resolved_trends = analyse_spending_trends(current_filtered, previous_expenses)

    if resolved_trends is not None:
        trend = resolved_trends["trend"]
        abs_change = resolved_trends["absolute_change"]
        pct_change = resolved_trends["percentage_change"]
        trend_data = {
            "current_total": resolved_trends["current_total"],
            "previous_total": resolved_trends["previous_total"],
            "absolute_change": abs_change,
            "percentage_change": pct_change,
        }

        if trend == "increased":
            insights.append({
                "type": "spending_increased",
                "severity": "warning",
                "category": None,
                "message": (
                    f"Total spending increased by {abs_change} ({pct_change}%) "
                    "compared with the previous period."
                ),
                "data": trend_data,
            })
        elif trend == "decreased":
            insights.append({
                "type": "spending_decreased",
                "severity": "info",
                "category": None,
                "message": (
                    f"Total spending decreased by {abs(abs_change)} "
                    f"({abs(pct_change)}%) compared with the previous period."
                ),
                "data": trend_data,
            })
        else:
            insights.append({
                "type": "spending_unchanged",
                "severity": "info",
                "category": None,
                "message": "Total spending is unchanged compared with the previous period.",
                "data": trend_data,
            })

    resolved_budget_comparison = budget_comparison
    if resolved_budget_comparison is None and budgets:
        category_spending = calculate_category_spending(
            expenses, period, period_start, period_end
        )
        resolved_budget_comparison = evaluate_spending_against_budget(
            category_spending, budgets
        )

    if resolved_budget_comparison:
        for item in resolved_budget_comparison:
            status = item["status"]
            category = item["category"]
            allocated = item["allocated"]
            spent = item["spent"]
            remaining = item["remaining"]
            utilization_pct = item["utilization_pct"]
            budget_data = {
                "allocated": allocated,
                "spent": spent,
                "remaining": remaining,
                "utilization_pct": utilization_pct,
            }

            if status == "over_budget":
                if spent > allocated:
                    overspent = _round_money(abs(remaining))
                    message = (
                        f"Spending in '{category}' exceeded the budget of "
                        f"{allocated} by {overspent}."
                    )
                else:
                    message = (
                        f"Spending in '{category}' reached 100% of the budget "
                        f"({allocated})."
                    )
                insights.append({
                    "type": "budget_exceeded",
                    "severity": "alert",
                    "category": category,
                    "message": message,
                    "data": budget_data,
                })
            elif status == "near_limit":
                insights.append({
                    "type": "budget_near_limit",
                    "severity": "warning",
                    "category": category,
                    "message": (
                        f"Spending in '{category}' is at {utilization_pct}% of "
                        f"the budget ({spent} of {allocated})."
                    ),
                    "data": budget_data,
                })

    return insights


def generate_spending_summary(
    expenses: List[Dict[str, Any]],
    period: Optional[str] = None,
    period_start: Optional[str] = None,
    period_end: Optional[str] = None,
    previous_expenses: Optional[List[Dict[str, Any]]] = None,
    budgets: Optional[List[Dict[str, Any]]] = None,
    top_categories_limit: int = 5,
) -> Dict[str, Any]:
    """Combine available Spending Engine results into a structured summary.

    Avoids duplicate calculations and handles optional data cleanly.
    Suitable for agents and the frontend.

    Args:
        expenses: List of expense dicts for the current period.
        period: Optional "YYYY-MM" string to filter by calendar month.
        period_start: Optional start date (ISO-8601) for custom range.
        period_end: Optional end date (ISO-8601) for custom range.
        previous_expenses: Optional list of expense dicts for the previous period.
        budgets: Optional list of budget dicts for budget comparison.
        top_categories_limit: Maximum number of top categories to include.

    Returns:
        Dict with keys:
            period (Optional[str])
            period_start (Optional[str])
            period_end (Optional[str])
            total_spending (Decimal)
            category_spending (Dict[str, Decimal])
            average_daily_spending (Decimal)
            top_categories (List[Dict[str, Any]])
            trends (Optional[Dict[str, Any]])
            budget_comparison (Optional[List[Dict[str, Any]]])
            insights (List[Dict[str, Any]])
    """
    current_filtered = _filter_expenses_by_period(
        expenses, period, period_start, period_end
    )

    category_spending = calculate_category_spending(current_filtered)

    if category_spending:
        total_spending = add_money(*category_spending.values())
    else:
        total_spending = Decimal("0.00")

    days = _days_in_period(period, period_start, period_end)
    if total_spending > 0 and days > 0:
        average_daily_spending = _round_money(total_spending / Decimal(days))
    else:
        average_daily_spending = Decimal("0.00")

    top_categories: List[Dict[str, Any]] = []
    if category_spending and total_spending > 0:
        ranked = sorted(
            category_spending.items(), key=lambda item: item[1], reverse=True
        )
        for category, amount in ranked[:top_categories_limit]:
            pct = _round_money(
                (amount / total_spending) * Decimal("100"), decimal_places=4
            )
            top_categories.append({
                "category": category,
                "amount": _round_money(amount),
                "percentage_of_total": pct,
            })

    trends: Optional[Dict[str, Any]] = None
    if previous_expenses is not None:
        trends = analyse_spending_trends(current_filtered, previous_expenses)

    budget_comparison: Optional[List[Dict[str, Any]]] = None
    if budgets is not None:
        budget_comparison = evaluate_spending_against_budget(
            category_spending, budgets
        )

    insights = generate_spending_insights(
        current_filtered,
        top_categories=top_categories,
        trends=trends,
        budget_comparison=budget_comparison,
    )

    return {
        "period": period,
        "period_start": period_start,
        "period_end": period_end,
        "total_spending": _round_money(total_spending),
        "category_spending": category_spending,
        "average_daily_spending": average_daily_spending,
        "top_categories": top_categories,
        "trends": trends,
        "budget_comparison": budget_comparison,
        "insights": insights,
    }


# ---------------------------------------------------------------------------
# End of Step 4
# ---------------------------------------------------------------------------
