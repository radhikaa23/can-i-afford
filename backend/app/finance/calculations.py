"""
Financial calculation engine for TaskPilot Finance AI.

All monetary calculations use Python's Decimal type for exact precision.
No floats are used for financial arithmetic. Functions are pure, independent,
and have no database, API, LangChain, LangGraph, or LLM dependencies.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_HALF_UP
from typing import TypedDict, Union


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------

Numeric = Union[Decimal, str, int]


class PurchaseImpactResult(TypedDict):
    remaining_available: Decimal
    remaining_savings: Decimal
    purchase_affordable: bool


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MONEY_QUANTIZE = Decimal("0.01")
PERCENT_QUANTIZE = Decimal("0.0001")

VALID_ROUNDING_MODES = {
    "ROUND_CEILING": ROUND_CEILING,
    "ROUND_DOWN": "ROUND_DOWN",
    "ROUND_FLOOR": "ROUND_FLOOR",
    "ROUND_HALF_DOWN": "ROUND_HALF_DOWN",
    "ROUND_HALF_EVEN": "ROUND_HALF_EVEN",
    "ROUND_HALF_UP": ROUND_HALF_UP,
    "ROUND_UP": "ROUND_UP",
    "ROUND_05UP": "ROUND_05UP",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _to_decimal(value: Numeric, field_name: str = "value") -> Decimal:
    """Convert an accepted numeric input to Decimal, validating along the way."""
    if isinstance(value, bool):
        raise TypeError(f"{field_name} must be a number, not bool")
    if isinstance(value, float):
        raise TypeError(
            f"{field_name} must be Decimal, str, or int — float is not allowed "
            "for monetary values"
        )
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, str):
        try:
            return Decimal(value.strip())
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise ValueError(
                f"{field_name} must be a numeric string, got {value!r}"
            ) from exc
    raise TypeError(
        f"{field_name} must be Decimal, str, or int, got {type(value).__name__}"
    )


def _require_non_negative(value: Decimal, field_name: str = "value") -> Decimal:
    """Ensure a Decimal value is not negative."""
    if value < 0:
        raise ValueError(f"{field_name} must be non-negative, got {value}")
    return value


def _require_positive(value: Decimal, field_name: str = "value") -> Decimal:
    """Ensure a Decimal value is strictly positive."""
    if value <= 0:
        raise ValueError(f"{field_name} must be positive, got {value}")
    return value


def _round_money(
    value: Decimal, decimal_places: int = 2, rounding: str = "ROUND_HALF_UP"
) -> Decimal:
    """Round a monetary value to the specified precision and rounding policy."""
    if decimal_places < 0:
        raise ValueError("decimal_places must be non-negative")
    if rounding not in VALID_ROUNDING_MODES:
        raise ValueError(
            f"Invalid rounding mode '{rounding}'. "
            f"Valid modes: {sorted(VALID_ROUNDING_MODES)}"
        )
    quantize_str = Decimal(1).scaleb(-decimal_places)
    return value.quantize(quantize_str, rounding=VALID_ROUNDING_MODES[rounding])


# ---------------------------------------------------------------------------
# 1. Basic Monetary Operations
# ---------------------------------------------------------------------------

def add_money(*amounts: Numeric) -> Decimal:
    """Add one or more monetary amounts."""
    if not amounts:
        raise ValueError("add_money requires at least one amount")
    total = Decimal("0")
    for amount in amounts:
        total += _require_non_negative(_to_decimal(amount), "amount")
    return _round_money(total)


def subtract_money(base: Numeric, *amounts: Numeric) -> Decimal:
    """Subtract one or more amounts from a base value."""
    result = _require_non_negative(_to_decimal(base), "base")
    for amount in amounts:
        result -= _require_non_negative(_to_decimal(amount), "amount")
    return _round_money(result)


def calculate_percentage(amount: Numeric, percent: Numeric) -> Decimal:
    """Calculate a percentage of a given amount: amount * (percent / 100)."""
    amount_d = _require_non_negative(_to_decimal(amount), "amount")
    percent_d = _require_non_negative(_to_decimal(percent), "percent")
    result = (amount_d * percent_d) / Decimal("100")
    return _round_money(result)


def calculate_percentage_change(original: Numeric, new: Numeric) -> Decimal:
    """Calculate percentage increase/decrease: ((new - original) / original) * 100."""
    original_d = _require_positive(_to_decimal(original), "original")
    new_d = _require_non_negative(_to_decimal(new), "new")
    result = ((new_d - original_d) / original_d) * Decimal("100")
    return _round_money(result, decimal_places=4)


def calculate_average(*amounts: Numeric) -> Decimal:
    """Calculate the average of monetary values."""
    if not amounts:
        raise ValueError("calculate_average requires at least one amount")
    total = Decimal("0")
    for amount in amounts:
        total += _require_non_negative(_to_decimal(amount), "amount")
    return _round_money(total / Decimal(len(amounts)))


# ---------------------------------------------------------------------------
# 2. Budget and Savings Calculations
# ---------------------------------------------------------------------------

def calculate_remaining_balance(income: Numeric, *deductions: Numeric) -> Decimal:
    """Calculate remaining balance: income - sum(deductions). Can be negative."""
    income_d = _require_non_negative(_to_decimal(income), "income")
    result = income_d
    for deduction in deductions:
        result -= _require_non_negative(_to_decimal(deduction), "deduction")
    return _round_money(result)


def calculate_savings_rate(income: Numeric, savings: Numeric) -> Decimal:
    """Calculate savings as a percentage of income: (savings / income) * 100."""
    income_d = _require_positive(_to_decimal(income), "income")
    savings_d = _require_non_negative(_to_decimal(savings), "savings")
    result = (savings_d / income_d) * Decimal("100")
    return _round_money(result, decimal_places=4)


def calculate_monthly_savings(income: Numeric, expenses: Numeric) -> Decimal:
    """Calculate monthly savings capacity: income - expenses. Can be negative."""
    income_d = _require_non_negative(_to_decimal(income), "income")
    expenses_d = _require_non_negative(_to_decimal(expenses), "expenses")
    return _round_money(income_d - expenses_d)


def calculate_expense_ratio(expenses: Numeric, income: Numeric) -> Decimal:
    """Calculate expenses as a percentage of income: (expenses / income) * 100."""
    expenses_d = _require_non_negative(_to_decimal(expenses), "expenses")
    income_d = _require_positive(_to_decimal(income), "income")
    result = (expenses_d / income_d) * Decimal("100")
    return _round_money(result, decimal_places=4)


def calculate_debt_to_income_ratio(debt_payments: Numeric, income: Numeric) -> Decimal:
    """Calculate debt payments as a percentage of income: (debt / income) * 100."""
    debt_d = _require_non_negative(_to_decimal(debt_payments), "debt_payments")
    income_d = _require_positive(_to_decimal(income), "income")
    result = (debt_d / income_d) * Decimal("100")
    return _round_money(result, decimal_places=4)


# ---------------------------------------------------------------------------
# 3. Savings Goal Calculations
# ---------------------------------------------------------------------------

def calculate_months_to_goal(
    monthly_savings: Numeric,
    target_amount: Numeric,
    current_amount: Numeric = Decimal("0"),
) -> int:
    """Calculate the number of months required to reach a savings goal."""
    monthly_d = _to_decimal(monthly_savings, "monthly_savings")
    target_d = _require_non_negative(_to_decimal(target_amount), "target_amount")
    current_d = _require_non_negative(_to_decimal(current_amount), "current_amount")

    if current_d >= target_d:
        return 0

    if monthly_d <= 0:
        raise ValueError(
            "monthly_savings must be greater than zero when "
            "current_amount < target_amount"
        )

    remaining = target_d - current_d
    months = remaining / monthly_d
    return int(months.to_integral_value(rounding=ROUND_CEILING))


def calculate_required_monthly_saving(
    target_amount: Numeric,
    current_amount: Numeric,
    months: int,
) -> Decimal:
    """Calculate the monthly savings required to reach a target by a deadline."""
    target_d = _require_non_negative(_to_decimal(target_amount), "target_amount")
    current_d = _require_non_negative(_to_decimal(current_amount), "current_amount")
    if months <= 0:
        raise ValueError("months must be a positive integer")
    shortfall = target_d - current_d
    if shortfall <= 0:
        return Decimal("0")
    return _round_money(shortfall / Decimal(months))


def calculate_goal_progress(current_amount: Numeric, target_amount: Numeric) -> Decimal:
    """Calculate the percentage of a savings goal completed: (current / target) * 100."""
    current_d = _require_non_negative(_to_decimal(current_amount), "current_amount")
    target_d = _require_positive(_to_decimal(target_amount), "target_amount")
    result = (current_d / target_d) * Decimal("100")
    return _round_money(result, decimal_places=4)


def calculate_goal_shortfall(target_amount: Numeric, current_amount: Numeric) -> Decimal:
    """Calculate the remaining amount needed: max(0, target - current)."""
    target_d = _require_non_negative(_to_decimal(target_amount), "target_amount")
    current_d = _require_non_negative(_to_decimal(current_amount), "current_amount")
    shortfall = target_d - current_d
    if shortfall < 0:
        shortfall = Decimal("0")
    return _round_money(shortfall)


def calculate_goal_delay(
    monthly_savings: Numeric,
    target_amount: Numeric,
    current_amount: Numeric,
    purchase_cost: Numeric,
) -> int:
    """Calculate how much a purchase delays reaching a savings goal (additional months)."""
    monthly_d = _to_decimal(monthly_savings, "monthly_savings")
    target_d = _require_non_negative(_to_decimal(target_amount), "target_amount")
    current_d = _require_non_negative(_to_decimal(current_amount), "current_amount")
    purchase_d = _require_non_negative(_to_decimal(purchase_cost), "purchase_cost")

    months_without = calculate_months_to_goal(monthly_d, target_d, current_d)

    current_after_purchase = current_d - purchase_d
    if current_after_purchase < 0:
        current_after_purchase = Decimal("0")
    months_with = calculate_months_to_goal(monthly_d, target_d, current_after_purchase)

    return max(0, months_with - months_without)


# ---------------------------------------------------------------------------
# 4. Purchase Calculations
# ---------------------------------------------------------------------------

def calculate_installment(
    purchase_amount: Numeric,
    num_installments: int,
) -> Decimal:
    """Calculate equal monthly installments for a purchase (zero-interest)."""
    amount_d = _require_non_negative(_to_decimal(purchase_amount), "purchase_amount")
    if num_installments <= 0:
        raise ValueError("num_installments must be a positive integer")
    return _round_money(amount_d / Decimal(num_installments))


def calculate_purchase_impact(
    available_money: Numeric,
    purchase_cost: Numeric,
    current_savings: Numeric,
) -> PurchaseImpactResult:
    """Calculate the impact of a purchase on available money and savings."""
    available_d = _require_non_negative(
        _to_decimal(available_money), "available_money"
    )
    cost_d = _require_non_negative(_to_decimal(purchase_cost), "purchase_cost")
    savings_d = _require_non_negative(_to_decimal(current_savings), "current_savings")

    remaining_available = available_d - cost_d
    remaining_savings = savings_d
    affordable = remaining_available >= 0

    return PurchaseImpactResult(
        remaining_available=_round_money(remaining_available),
        remaining_savings=_round_money(remaining_savings),
        purchase_affordable=affordable,
    )


# ---------------------------------------------------------------------------
# 5. Supporting Utility
# ---------------------------------------------------------------------------

def round_money(
    value: Numeric,
    decimal_places: int = 2,
    rounding: str = "ROUND_HALF_UP",
) -> Decimal:
    """Round a monetary value according to the specified precision and policy."""
    value_d = _to_decimal(value, "value")
    return _round_money(value_d, decimal_places=decimal_places, rounding=rounding)
