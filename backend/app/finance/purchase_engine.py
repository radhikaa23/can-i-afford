"""
Purchase Engine V1 for TaskPilot Finance AI.

Deterministic financial business-logic module for evaluating personal
purchases, down payments, loans, EMIs, and affordability. All monetary
calculations use Python's Decimal type. No floats, no database access,
no API calls, no LangChain/LangGraph/Sarvam/FastAPI dependencies.
"""

from __future__ import annotations

from decimal import Decimal, localcontext
from typing import Any, Dict, List, Literal, Optional, Union

from app.finance.calculations import (
    _require_non_negative,
    _round_money,
    _to_decimal,
    add_money,
    calculate_debt_to_income_ratio,
    calculate_installment,
    calculate_percentage,
    calculate_remaining_balance,
    subtract_money,
)


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------

Numeric = Union[Decimal, str, int]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _require_positive_int(value: int, field_name: str) -> int:
    """Validate that a value is a strictly positive int (rejecting bool)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field_name} must be an int, got {type(value).__name__}")
    if value <= 0:
        raise ValueError(f"{field_name} must be a positive integer, got {value}")
    return value


# ---------------------------------------------------------------------------
# Step 1: Basic loan calculations (functions 1-4)
# ---------------------------------------------------------------------------

def calculate_down_payment(
    purchase_price: Numeric,
    *,
    fixed_amount: Optional[Numeric] = None,
    percentage: Optional[Numeric] = None,
) -> Decimal:
    """Calculate the down payment using either a fixed amount or a percentage.

    Exactly one of `fixed_amount` or `percentage` must be provided.
    Validates that the resulting down payment is non-negative and does not
    exceed the purchase price.

    Args:
        purchase_price: Total price of the purchase.
        fixed_amount: Optional fixed down payment amount.
        percentage: Optional down payment percentage (0 to 100).

    Returns:
        Down payment amount as Decimal, quantized to 2 decimal places.
    """
    price_d = _require_non_negative(
        _to_decimal(purchase_price, "purchase_price"), "purchase_price"
    )

    if (fixed_amount is None) == (percentage is None):
        raise ValueError(
            "Provide exactly one of fixed_amount or percentage"
        )

    if fixed_amount is not None:
        down_d = _require_non_negative(
            _to_decimal(fixed_amount, "fixed_amount"), "fixed_amount"
        )
    else:
        pct_d = _require_non_negative(
            _to_decimal(percentage, "percentage"), "percentage"
        )
        if pct_d > Decimal("100"):
            raise ValueError(
                f"percentage must be between 0 and 100, got {pct_d}"
            )
        down_d = calculate_percentage(price_d, pct_d)

    if down_d > price_d:
        raise ValueError(
            f"down payment ({down_d}) cannot exceed purchase_price ({price_d})"
        )

    return _round_money(down_d)


def calculate_loan_amount(
    purchase_price: Numeric,
    down_payment: Numeric,
) -> Decimal:
    """Calculate the loan principal: Purchase Price - Down Payment.

    Args:
        purchase_price: Total price of the purchase.
        down_payment: Upfront down payment amount.

    Returns:
        Loan amount as Decimal, quantized to 2 decimal places.
    """
    price_d = _require_non_negative(
        _to_decimal(purchase_price, "purchase_price"), "purchase_price"
    )
    down_d = _require_non_negative(
        _to_decimal(down_payment, "down_payment"), "down_payment"
    )

    if down_d > price_d:
        raise ValueError(
            f"down_payment ({down_d}) cannot exceed purchase_price ({price_d})"
        )

    return subtract_money(price_d, down_d)


def calculate_monthly_emi(
    loan_amount: Numeric,
    annual_interest_rate: Numeric,
    tenure_months: int,
) -> Decimal:
    """Calculate monthly EMI using the reducing-balance interest method.

    Formula:
        EMI = P * r * (1 + r)^n / ((1 + r)^n - 1)
    where P is principal, r is monthly interest rate (annual_rate / 1200),
    and n is loan tenure in months.

    Zero-interest loans are handled via equal monthly installments.

    Args:
        loan_amount: Principal loan amount.
        annual_interest_rate: Annual interest rate as a percentage (e.g. 12 for 12%).
        tenure_months: Loan tenure in months (positive integer).

    Returns:
        Rounded monthly EMI as Decimal, quantized to 2 decimal places.
    """
    principal = _require_non_negative(
        _to_decimal(loan_amount, "loan_amount"), "loan_amount"
    )
    annual_rate = _require_non_negative(
        _to_decimal(annual_interest_rate, "annual_interest_rate"),
        "annual_interest_rate",
    )
    n = _require_positive_int(tenure_months, "tenure_months")

    if principal == 0:
        return Decimal("0.00")

    if annual_rate == 0:
        return calculate_installment(principal, n)

    with localcontext() as ctx:
        ctx.prec = 28
        monthly_rate = annual_rate / Decimal("1200")
        factor = (Decimal("1") + monthly_rate) ** n
        emi = (principal * monthly_rate * factor) / (factor - Decimal("1"))

    return _round_money(emi)


def calculate_total_loan_cost(
    loan_amount: Numeric,
    annual_interest_rate: Numeric,
    tenure_months: int,
) -> Dict[str, Decimal]:
    """Calculate total repayment amount, total interest payable, and monthly EMI.

    Formulas:
        Total Repayment = EMI * Number of Months
        Total Interest = Total Repayment - Principal

    Args:
        loan_amount: Principal loan amount.
        annual_interest_rate: Annual interest rate as a percentage.
        tenure_months: Loan tenure in months (positive integer).

    Returns:
        Dict with keys:
            principal (Decimal)
            monthly_emi (Decimal)
            total_repayment (Decimal)
            total_interest (Decimal)
    """
    principal = _round_money(
        _require_non_negative(
            _to_decimal(loan_amount, "loan_amount"), "loan_amount"
        )
    )
    monthly_emi = calculate_monthly_emi(principal, annual_interest_rate, tenure_months)
    total_repayment = _round_money(monthly_emi * Decimal(tenure_months))
    total_interest = subtract_money(total_repayment, principal)

    return {
        "principal": principal,
        "monthly_emi": monthly_emi,
        "total_repayment": total_repayment,
        "total_interest": total_interest,
    }


# ---------------------------------------------------------------------------
# End of Step 1
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Step 2: EMI affordability (function 5)
# ---------------------------------------------------------------------------

def _validate_ratio_thresholds(
    warning: Numeric,
    limit: Numeric,
    label: str,
) -> tuple[Decimal, Decimal]:
    """Validate configurable warning/limit percentage thresholds."""
    warn_d = _require_non_negative(_to_decimal(warning, f"{label}_warning"), f"{label}_warning")
    limit_d = _require_non_negative(_to_decimal(limit, f"{label}_limit"), f"{label}_limit")
    if limit_d > Decimal("100"):
        raise ValueError(f"{label}_limit must not exceed 100, got {limit_d}")
    if warn_d > limit_d:
        raise ValueError(
            f"{label}_warning ({warn_d}) must not exceed {label}_limit ({limit_d})"
        )
    return warn_d, limit_d


def evaluate_emi_affordability(
    monthly_income: Numeric,
    proposed_emi: Numeric,
    existing_monthly_debt: Numeric = Decimal("0"),
    *,
    emi_ratio_warning: Numeric = Decimal("20"),
    emi_ratio_limit: Numeric = Decimal("30"),
    dti_warning: Numeric = Decimal("35"),
    dti_limit: Numeric = Decimal("45"),
) -> Dict[str, Any]:
    """Evaluate whether a proposed EMI is manageable relative to income and debt.

    Uses configurable thresholds for EMI-to-income and total debt-to-income
    (DTI) ratios rather than hardcoding a single universal percentage.

    Args:
        monthly_income: Gross or net monthly income.
        proposed_emi: Proposed monthly EMI for the new purchase.
        existing_monthly_debt: Existing monthly debt obligations.
        emi_ratio_warning: EMI-to-income warning threshold (%) (default 20).
        emi_ratio_limit: EMI-to-income upper limit (%) (default 30).
        dti_warning: Total DTI warning threshold (%) (default 35).
        dti_limit: Total DTI upper limit (%) (default 45).

    Returns:
        Dict with keys:
            monthly_income (Decimal)
            proposed_emi (Decimal)
            existing_monthly_debt (Decimal)
            total_monthly_debt (Decimal)
            remaining_income_after_debt (Decimal)
            emi_to_income_pct (Decimal)
            debt_to_income_pct (Decimal)
            status (Literal["affordable", "stretched", "unaffordable"])
            warnings (List[str])
    """
    income_d = _round_money(
        _require_non_negative(_to_decimal(monthly_income, "monthly_income"), "monthly_income")
    )
    emi_d = _round_money(
        _require_non_negative(_to_decimal(proposed_emi, "proposed_emi"), "proposed_emi")
    )
    existing_d = _round_money(
        _require_non_negative(
            _to_decimal(existing_monthly_debt, "existing_monthly_debt"),
            "existing_monthly_debt",
        )
    )

    emi_warn_d, emi_limit_d = _validate_ratio_thresholds(
        emi_ratio_warning, emi_ratio_limit, "emi_ratio"
    )
    dti_warn_d, dti_limit_d = _validate_ratio_thresholds(
        dti_warning, dti_limit, "dti"
    )

    total_debt = add_money(existing_d, emi_d)
    remaining_after_debt = calculate_remaining_balance(income_d, total_debt)
    warnings: List[str] = []

    if income_d == 0:
        emi_to_income_pct = Decimal("0.0000")
        debt_to_income_pct = Decimal("0.0000")
        if total_debt > 0:
            status: Literal["affordable", "stretched", "unaffordable"] = "unaffordable"
            warnings.append(
                "Monthly income is zero; debt obligations cannot be covered."
            )
        else:
            status = "affordable"
    else:
        emi_to_income_pct = calculate_debt_to_income_ratio(emi_d, income_d)
        debt_to_income_pct = calculate_debt_to_income_ratio(total_debt, income_d)

        is_unaffordable = False
        is_stretched = False

        if emi_to_income_pct > emi_limit_d:
            is_unaffordable = True
            warnings.append(
                f"Proposed EMI is {emi_to_income_pct}% of income, exceeding the "
                f"{emi_limit_d}% limit."
            )
        elif emi_to_income_pct > emi_warn_d:
            is_stretched = True
            warnings.append(
                f"Proposed EMI is {emi_to_income_pct}% of income, above the "
                f"{emi_warn_d}% warning threshold."
            )

        if debt_to_income_pct > dti_limit_d:
            is_unaffordable = True
            warnings.append(
                f"Total debt-to-income ratio is {debt_to_income_pct}%, exceeding "
                f"the {dti_limit_d}% limit."
            )
        elif debt_to_income_pct > dti_warn_d:
            is_stretched = True
            warnings.append(
                f"Total debt-to-income ratio is {debt_to_income_pct}%, above "
                f"the {dti_warn_d}% warning threshold."
            )

        if is_unaffordable:
            status = "unaffordable"
        elif is_stretched:
            status = "stretched"
        else:
            status = "affordable"

    return {
        "monthly_income": income_d,
        "proposed_emi": emi_d,
        "existing_monthly_debt": existing_d,
        "total_monthly_debt": total_debt,
        "remaining_income_after_debt": remaining_after_debt,
        "emi_to_income_pct": emi_to_income_pct,
        "debt_to_income_pct": debt_to_income_pct,
        "status": status,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# End of Step 2
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Step 3: Purchase affordability and impact (functions 6-7)
# ---------------------------------------------------------------------------

def evaluate_purchase_affordability(
    purchase_price: Numeric,
    current_savings: Numeric,
    monthly_income: Numeric,
    monthly_expenses: Numeric,
    existing_monthly_debt: Numeric = Decimal("0"),
    down_payment: Numeric = Decimal("0"),
    proposed_emi: Numeric = Decimal("0"),
    *,
    min_emergency_buffer: Numeric = Decimal("0"),
    emi_ratio_warning: Numeric = Decimal("20"),
    emi_ratio_limit: Numeric = Decimal("30"),
    dti_warning: Numeric = Decimal("35"),
    dti_limit: Numeric = Decimal("45"),
) -> Dict[str, Any]:
    """Evaluate whether a purchase is financially manageable.

    Checks upfront savings (including optional emergency buffer), monthly
    cash flow after expenses and debt, and EMI affordability thresholds
    when financing is used. Never assumes affordability from savings alone.

    Args:
        purchase_price: Total price of the purchase.
        current_savings: Currently available liquid savings.
        monthly_income: Monthly income.
        monthly_expenses: Recurring monthly non-debt expenses.
        existing_monthly_debt: Existing monthly debt obligations.
        down_payment: Required upfront payment (full price for cash purchases).
        proposed_emi: Proposed monthly EMI (0 for cash purchases).
        min_emergency_buffer: Minimum savings to retain after down payment.
        emi_ratio_warning: EMI-to-income warning threshold (%).
        emi_ratio_limit: EMI-to-income upper limit (%).
        dti_warning: Total DTI warning threshold (%).
        dti_limit: Total DTI upper limit (%).

    Returns:
        Dict with affordability flag, upfront/monthly figures, optional
        `emi_affordability` result, `reasons`, and `warnings`.
    """
    price_d = _round_money(
        _require_non_negative(_to_decimal(purchase_price, "purchase_price"), "purchase_price")
    )
    savings_d = _round_money(
        _require_non_negative(_to_decimal(current_savings, "current_savings"), "current_savings")
    )
    income_d = _round_money(
        _require_non_negative(_to_decimal(monthly_income, "monthly_income"), "monthly_income")
    )
    expenses_d = _round_money(
        _require_non_negative(_to_decimal(monthly_expenses, "monthly_expenses"), "monthly_expenses")
    )
    existing_d = _round_money(
        _require_non_negative(
            _to_decimal(existing_monthly_debt, "existing_monthly_debt"),
            "existing_monthly_debt",
        )
    )
    down_d = _round_money(
        _require_non_negative(_to_decimal(down_payment, "down_payment"), "down_payment")
    )
    emi_d = _round_money(
        _require_non_negative(_to_decimal(proposed_emi, "proposed_emi"), "proposed_emi")
    )
    buffer_d = _round_money(
        _require_non_negative(
            _to_decimal(min_emergency_buffer, "min_emergency_buffer"),
            "min_emergency_buffer",
        )
    )

    if down_d > price_d:
        raise ValueError(
            f"down_payment ({down_d}) cannot exceed purchase_price ({price_d})"
        )

    required_upfront = down_d
    remaining_savings = subtract_money(savings_d, required_upfront)
    monthly_burden = add_money(expenses_d, existing_d, emi_d)
    remaining_cashflow = calculate_remaining_balance(income_d, monthly_burden)

    reasons: List[str] = []
    warnings: List[str] = []
    affordable = True

    if remaining_savings < 0:
        affordable = False
        shortfall = _round_money(abs(remaining_savings))
        reasons.append(
            f"Insufficient savings for upfront payment (shortfall of {shortfall})."
        )
    elif remaining_savings < buffer_d:
        affordable = False
        reasons.append(
            f"Remaining savings ({remaining_savings}) would fall below the "
            f"minimum emergency buffer ({buffer_d})."
        )
        warnings.append(
            f"Emergency buffer breached after paying {required_upfront} upfront."
        )

    if remaining_cashflow < 0:
        affordable = False
        deficit = _round_money(abs(remaining_cashflow))
        reasons.append(
            f"Monthly obligations exceed income by {deficit}."
        )

    emi_affordability: Optional[Dict[str, Any]] = None
    if emi_d > 0:
        emi_affordability = evaluate_emi_affordability(
            monthly_income=income_d,
            proposed_emi=emi_d,
            existing_monthly_debt=existing_d,
            emi_ratio_warning=emi_ratio_warning,
            emi_ratio_limit=emi_ratio_limit,
            dti_warning=dti_warning,
            dti_limit=dti_limit,
        )
        warnings.extend(emi_affordability["warnings"])
        if emi_affordability["status"] == "unaffordable":
            affordable = False
            reasons.append("Proposed EMI exceeds affordability thresholds.")
        elif emi_affordability["status"] == "stretched":
            reasons.append("Proposed EMI is within limits but stretches monthly budget.")

    if affordable and not reasons:
        reasons.append(
            f"Savings retain {remaining_savings} after upfront payment and "
            f"monthly cash flow remains {remaining_cashflow}."
        )

    return {
        "affordable": affordable,
        "required_upfront": required_upfront,
        "remaining_savings": remaining_savings,
        "monthly_income": income_d,
        "monthly_expenses": expenses_d,
        "existing_monthly_debt": existing_d,
        "proposed_emi": emi_d,
        "monthly_financial_burden": monthly_burden,
        "remaining_monthly_cashflow": remaining_cashflow,
        "emi_affordability": emi_affordability,
        "reasons": reasons,
        "warnings": warnings,
    }


def evaluate_purchase_impact(
    current_savings: Numeric,
    monthly_income: Numeric,
    monthly_expenses: Numeric,
    existing_monthly_debt: Numeric = Decimal("0"),
    upfront_payment: Numeric = Decimal("0"),
    proposed_emi: Numeric = Decimal("0"),
) -> Dict[str, Any]:
    """Calculate the deterministic financial impact of a proposed purchase.

    Shows before/after changes to available savings, monthly commitments,
    and monthly cash flow.

    Args:
        current_savings: Currently available liquid savings.
        monthly_income: Monthly income.
        monthly_expenses: Recurring monthly non-debt expenses.
        existing_monthly_debt: Existing monthly debt obligations.
        upfront_payment: Amount paid upfront (down payment or full cash price).
        proposed_emi: Proposed monthly EMI (0 for cash purchases).

    Returns:
        Dict with before/after savings, commitments, and cash flow figures.
    """
    savings_d = _round_money(
        _require_non_negative(_to_decimal(current_savings, "current_savings"), "current_savings")
    )
    income_d = _round_money(
        _require_non_negative(_to_decimal(monthly_income, "monthly_income"), "monthly_income")
    )
    expenses_d = _round_money(
        _require_non_negative(_to_decimal(monthly_expenses, "monthly_expenses"), "monthly_expenses")
    )
    existing_d = _round_money(
        _require_non_negative(
            _to_decimal(existing_monthly_debt, "existing_monthly_debt"),
            "existing_monthly_debt",
        )
    )
    upfront_d = _round_money(
        _require_non_negative(_to_decimal(upfront_payment, "upfront_payment"), "upfront_payment")
    )
    emi_d = _round_money(
        _require_non_negative(_to_decimal(proposed_emi, "proposed_emi"), "proposed_emi")
    )

    savings_after = subtract_money(savings_d, upfront_d)
    savings_change = _round_money(savings_after - savings_d)

    existing_commitments = add_money(expenses_d, existing_d)
    new_commitments = add_money(existing_commitments, emi_d)

    cashflow_before = calculate_remaining_balance(income_d, existing_commitments)
    cashflow_after = calculate_remaining_balance(income_d, new_commitments)
    cashflow_change = _round_money(cashflow_after - cashflow_before)

    return {
        "savings_before": savings_d,
        "savings_after": savings_after,
        "savings_change": savings_change,
        "existing_monthly_commitments": existing_commitments,
        "new_monthly_commitments": new_commitments,
        "monthly_cashflow_before": cashflow_before,
        "monthly_cashflow_after": cashflow_after,
        "monthly_cashflow_change": cashflow_change,
        "remaining_monthly_income": cashflow_after,
    }


# ---------------------------------------------------------------------------
# End of Step 3
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Step 4: Purchase plan (function 8)
# ---------------------------------------------------------------------------

def generate_purchase_plan(
    purchase_name: str,
    purchase_price: Numeric,
    current_savings: Numeric,
    monthly_income: Numeric,
    monthly_expenses: Numeric,
    existing_monthly_debt: Numeric = Decimal("0"),
    *,
    purchase_type: str = "general",
    payment_mode: Literal["cash", "financed"] = "financed",
    down_payment_amount: Optional[Numeric] = None,
    down_payment_pct: Optional[Numeric] = None,
    annual_interest_rate: Numeric = Decimal("0"),
    tenure_months: Optional[int] = None,
    min_emergency_buffer: Numeric = Decimal("0"),
    emi_ratio_warning: Numeric = Decimal("20"),
    emi_ratio_limit: Numeric = Decimal("30"),
    dti_warning: Numeric = Decimal("35"),
    dti_limit: Numeric = Decimal("45"),
) -> Dict[str, Any]:
    """Generate a complete structured purchase plan for cash or financed buys.

    Reuses all previous Purchase Engine functions to avoid duplicate
    calculations. Output is suitable for LangGraph agents and the frontend.

    Args:
        purchase_name: Human-readable name (e.g. "Royal Enfield Classic 350").
        purchase_price: Total price of the purchase.
        current_savings: Currently available liquid savings.
        monthly_income: Monthly income.
        monthly_expenses: Recurring monthly non-debt expenses.
        existing_monthly_debt: Existing monthly debt obligations.
        purchase_type: Optional category label (e.g. "vehicle", "gadget").
        payment_mode: "cash" or "financed".
        down_payment_amount: Fixed down payment (financed mode).
        down_payment_pct: Percentage down payment (financed mode).
        annual_interest_rate: Annual interest rate % (financed mode).
        tenure_months: Loan tenure in months (required if loan_amount > 0).
        min_emergency_buffer: Minimum savings to retain after upfront payment.
        emi_ratio_warning: EMI-to-income warning threshold (%).
        emi_ratio_limit: EMI-to-income upper limit (%).
        dti_warning: Total DTI warning threshold (%).
        dti_limit: Total DTI upper limit (%).

    Returns:
        Structured purchase plan dict with purchase details, loan breakdown,
        affordability evaluation, financial impact, and warnings.
    """
    if payment_mode not in ("cash", "financed"):
        raise ValueError(
            f"payment_mode must be 'cash' or 'financed', got {payment_mode!r}"
        )

    price_d = _round_money(
        _require_non_negative(_to_decimal(purchase_price, "purchase_price"), "purchase_price")
    )
    annual_rate_d = _require_non_negative(
        _to_decimal(annual_interest_rate, "annual_interest_rate"),
        "annual_interest_rate",
    )

    if payment_mode == "cash":
        down_payment = price_d
        loan_amount = Decimal("0.00")
        effective_rate = Decimal("0")
        effective_tenure = 0
        monthly_emi = Decimal("0.00")
        total_repayment = price_d
        total_interest = Decimal("0.00")
    else:
        if down_payment_amount is None and down_payment_pct is None:
            down_payment = Decimal("0.00")
        else:
            down_payment = calculate_down_payment(
                price_d,
                fixed_amount=down_payment_amount,
                percentage=down_payment_pct,
            )

        loan_amount = calculate_loan_amount(price_d, down_payment)
        effective_rate = annual_rate_d

        if loan_amount == 0:
            effective_tenure = 0
            monthly_emi = Decimal("0.00")
            total_repayment = price_d
            total_interest = Decimal("0.00")
        else:
            if tenure_months is None:
                raise ValueError(
                    "tenure_months is required for financed purchases with a non-zero loan_amount"
                )
            effective_tenure = _require_positive_int(tenure_months, "tenure_months")
            loan_cost = calculate_total_loan_cost(
                loan_amount, effective_rate, effective_tenure
            )
            monthly_emi = loan_cost["monthly_emi"]
            total_repayment = loan_cost["total_repayment"]
            total_interest = loan_cost["total_interest"]

    affordability = evaluate_purchase_affordability(
        purchase_price=price_d,
        current_savings=current_savings,
        monthly_income=monthly_income,
        monthly_expenses=monthly_expenses,
        existing_monthly_debt=existing_monthly_debt,
        down_payment=down_payment,
        proposed_emi=monthly_emi,
        min_emergency_buffer=min_emergency_buffer,
        emi_ratio_warning=emi_ratio_warning,
        emi_ratio_limit=emi_ratio_limit,
        dti_warning=dti_warning,
        dti_limit=dti_limit,
    )

    impact = evaluate_purchase_impact(
        current_savings=current_savings,
        monthly_income=monthly_income,
        monthly_expenses=monthly_expenses,
        existing_monthly_debt=existing_monthly_debt,
        upfront_payment=down_payment,
        proposed_emi=monthly_emi,
    )

    return {
        "purchase_name": purchase_name,
        "purchase_type": purchase_type,
        "payment_mode": payment_mode,
        "purchase_price": price_d,
        "down_payment": down_payment,
        "loan_amount": loan_amount,
        "annual_interest_rate": effective_rate,
        "tenure_months": effective_tenure,
        "monthly_emi": monthly_emi,
        "total_repayment": total_repayment,
        "total_interest": total_interest,
        "affordability": affordability,
        "impact": impact,
        "warnings": list(affordability["warnings"]),
    }


# ---------------------------------------------------------------------------
# End of Step 4
# ---------------------------------------------------------------------------
