"""
Purchase tools for TaskPilot Finance AI.

Thin LangChain StructuredTool wrappers over app.finance.purchase_engine.
All calculations stay inside purchase_engine.py; monetary values are preserved
as Decimal strings in outputs.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.finance.purchase_engine import (
    calculate_down_payment,
    calculate_loan_amount,
    calculate_total_loan_cost,
    evaluate_emi_affordability,
    evaluate_purchase_affordability,
    evaluate_purchase_impact,
    generate_purchase_plan as _engine_purchase_plan,
)
from app.tools._common import MoneyInput, error_result, ok_result, parse_money


# ---------------------------------------------------------------------------
# Input schemas
# ---------------------------------------------------------------------------

class PurchaseEmiInput(BaseModel):
    purchase_price: MoneyInput = Field(..., description="Total purchase price.")
    tenure_months: int = Field(..., description="Loan tenure in months (positive int).")
    annual_interest_rate: MoneyInput = Field(
        default="0", description="Annual interest rate percentage (e.g. '12' for 12%)."
    )
    down_payment_amount: Optional[MoneyInput] = Field(
        default=None, description="Fixed down payment amount."
    )
    down_payment_pct: Optional[MoneyInput] = Field(
        default=None, description="Down payment percentage (0 to 100)."
    )


class EmiAffordabilityInput(BaseModel):
    monthly_income: MoneyInput = Field(...)
    proposed_emi: MoneyInput = Field(...)
    existing_monthly_debt: MoneyInput = Field(default="0")
    emi_ratio_warning: MoneyInput = Field(default="20")
    emi_ratio_limit: MoneyInput = Field(default="30")
    dti_warning: MoneyInput = Field(default="35")
    dti_limit: MoneyInput = Field(default="45")


class PurchaseAffordabilityInput(BaseModel):
    purchase_price: MoneyInput = Field(...)
    current_savings: MoneyInput = Field(...)
    monthly_income: MoneyInput = Field(...)
    monthly_expenses: MoneyInput = Field(...)
    existing_monthly_debt: MoneyInput = Field(default="0")
    down_payment: MoneyInput = Field(default="0")
    proposed_emi: MoneyInput = Field(default="0")
    min_emergency_buffer: MoneyInput = Field(default="0")
    emi_ratio_warning: MoneyInput = Field(default="20")
    emi_ratio_limit: MoneyInput = Field(default="30")
    dti_warning: MoneyInput = Field(default="35")
    dti_limit: MoneyInput = Field(default="45")


class GeneratePurchasePlanInput(BaseModel):
    purchase_name: str = Field(..., description="Name of the item or purchase.")
    purchase_price: MoneyInput = Field(...)
    current_savings: MoneyInput = Field(...)
    monthly_income: MoneyInput = Field(...)
    monthly_expenses: MoneyInput = Field(...)
    existing_monthly_debt: MoneyInput = Field(default="0")
    purchase_type: str = Field(default="general")
    payment_mode: Literal["cash", "financed"] = Field(default="financed")
    down_payment_amount: Optional[MoneyInput] = Field(default=None)
    down_payment_pct: Optional[MoneyInput] = Field(default=None)
    annual_interest_rate: MoneyInput = Field(default="0")
    tenure_months: Optional[int] = Field(default=None)
    min_emergency_buffer: MoneyInput = Field(default="0")
    emi_ratio_warning: MoneyInput = Field(default="20")
    emi_ratio_limit: MoneyInput = Field(default="30")
    dti_warning: MoneyInput = Field(default="35")
    dti_limit: MoneyInput = Field(default="45")


# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------

def _calculate_purchase_emi(
    purchase_price: MoneyInput,
    tenure_months: int,
    annual_interest_rate: MoneyInput = "0",
    down_payment_amount: Optional[MoneyInput] = None,
    down_payment_pct: Optional[MoneyInput] = None,
) -> Dict[str, Any]:
    try:
        price_d = parse_money(purchase_price, "purchase_price")
        if down_payment_amount is None and down_payment_pct is None:
            down_payment = Decimal("0.00")
        else:
            down_payment = calculate_down_payment(
                price_d,
                fixed_amount=(
                    parse_money(down_payment_amount, "down_payment_amount")
                    if down_payment_amount is not None
                    else None
                ),
                percentage=(
                    parse_money(down_payment_pct, "down_payment_pct")
                    if down_payment_pct is not None
                    else None
                ),
            )
        loan_amount = calculate_loan_amount(price_d, down_payment)
        loan_cost = calculate_total_loan_cost(
            loan_amount=loan_amount,
            annual_interest_rate=parse_money(annual_interest_rate, "annual_interest_rate"),
            tenure_months=tenure_months,
        )
        return ok_result(
            "calculate_purchase_emi",
            {
                "purchase_price": price_d,
                "down_payment": down_payment,
                **loan_cost,
            },
        )
    except (ValueError, TypeError) as exc:
        return error_result("calculate_purchase_emi", exc)


def _check_emi_affordability(
    monthly_income: MoneyInput,
    proposed_emi: MoneyInput,
    existing_monthly_debt: MoneyInput = "0",
    emi_ratio_warning: MoneyInput = "20",
    emi_ratio_limit: MoneyInput = "30",
    dti_warning: MoneyInput = "35",
    dti_limit: MoneyInput = "45",
) -> Dict[str, Any]:
    try:
        result = evaluate_emi_affordability(
            monthly_income=parse_money(monthly_income, "monthly_income"),
            proposed_emi=parse_money(proposed_emi, "proposed_emi"),
            existing_monthly_debt=parse_money(
                existing_monthly_debt, "existing_monthly_debt"
            ),
            emi_ratio_warning=parse_money(emi_ratio_warning, "emi_ratio_warning"),
            emi_ratio_limit=parse_money(emi_ratio_limit, "emi_ratio_limit"),
            dti_warning=parse_money(dti_warning, "dti_warning"),
            dti_limit=parse_money(dti_limit, "dti_limit"),
        )
        return ok_result("check_emi_affordability", result)
    except (ValueError, TypeError) as exc:
        return error_result("check_emi_affordability", exc)


def _check_purchase_affordability(
    purchase_price: MoneyInput,
    current_savings: MoneyInput,
    monthly_income: MoneyInput,
    monthly_expenses: MoneyInput,
    existing_monthly_debt: MoneyInput = "0",
    down_payment: MoneyInput = "0",
    proposed_emi: MoneyInput = "0",
    min_emergency_buffer: MoneyInput = "0",
    emi_ratio_warning: MoneyInput = "20",
    emi_ratio_limit: MoneyInput = "30",
    dti_warning: MoneyInput = "35",
    dti_limit: MoneyInput = "45",
) -> Dict[str, Any]:
    try:
        price_d = parse_money(purchase_price, "purchase_price")
        savings_d = parse_money(current_savings, "current_savings")
        income_d = parse_money(monthly_income, "monthly_income")
        expenses_d = parse_money(monthly_expenses, "monthly_expenses")
        existing_d = parse_money(existing_monthly_debt, "existing_monthly_debt")
        down_d = parse_money(down_payment, "down_payment")
        emi_d = parse_money(proposed_emi, "proposed_emi")
        buffer_d = parse_money(min_emergency_buffer, "min_emergency_buffer")

        affordability = evaluate_purchase_affordability(
            purchase_price=price_d,
            current_savings=savings_d,
            monthly_income=income_d,
            monthly_expenses=expenses_d,
            existing_monthly_debt=existing_d,
            down_payment=down_d,
            proposed_emi=emi_d,
            min_emergency_buffer=buffer_d,
            emi_ratio_warning=parse_money(emi_ratio_warning, "emi_ratio_warning"),
            emi_ratio_limit=parse_money(emi_ratio_limit, "emi_ratio_limit"),
            dti_warning=parse_money(dti_warning, "dti_warning"),
            dti_limit=parse_money(dti_limit, "dti_limit"),
        )
        impact = evaluate_purchase_impact(
            current_savings=savings_d,
            monthly_income=income_d,
            monthly_expenses=expenses_d,
            existing_monthly_debt=existing_d,
            upfront_payment=down_d,
            proposed_emi=emi_d,
        )
        return ok_result(
            "check_purchase_affordability",
            {"affordability": affordability, "impact": impact},
        )
    except (ValueError, TypeError) as exc:
        return error_result("check_purchase_affordability", exc)


def _generate_purchase_plan(
    purchase_name: str,
    purchase_price: MoneyInput,
    current_savings: MoneyInput,
    monthly_income: MoneyInput,
    monthly_expenses: MoneyInput,
    existing_monthly_debt: MoneyInput = "0",
    purchase_type: str = "general",
    payment_mode: Literal["cash", "financed"] = "financed",
    down_payment_amount: Optional[MoneyInput] = None,
    down_payment_pct: Optional[MoneyInput] = None,
    annual_interest_rate: MoneyInput = "0",
    tenure_months: Optional[int] = None,
    min_emergency_buffer: MoneyInput = "0",
    emi_ratio_warning: MoneyInput = "20",
    emi_ratio_limit: MoneyInput = "30",
    dti_warning: MoneyInput = "35",
    dti_limit: MoneyInput = "45",
) -> Dict[str, Any]:
    try:
        result = _engine_purchase_plan(
            purchase_name=purchase_name,
            purchase_price=parse_money(purchase_price, "purchase_price"),
            current_savings=parse_money(current_savings, "current_savings"),
            monthly_income=parse_money(monthly_income, "monthly_income"),
            monthly_expenses=parse_money(monthly_expenses, "monthly_expenses"),
            existing_monthly_debt=parse_money(
                existing_monthly_debt, "existing_monthly_debt"
            ),
            purchase_type=purchase_type,
            payment_mode=payment_mode,
            down_payment_amount=(
                parse_money(down_payment_amount, "down_payment_amount")
                if down_payment_amount is not None
                else None
            ),
            down_payment_pct=(
                parse_money(down_payment_pct, "down_payment_pct")
                if down_payment_pct is not None
                else None
            ),
            annual_interest_rate=parse_money(
                annual_interest_rate, "annual_interest_rate"
            ),
            tenure_months=tenure_months,
            min_emergency_buffer=parse_money(
                min_emergency_buffer, "min_emergency_buffer"
            ),
            emi_ratio_warning=parse_money(emi_ratio_warning, "emi_ratio_warning"),
            emi_ratio_limit=parse_money(emi_ratio_limit, "emi_ratio_limit"),
            dti_warning=parse_money(dti_warning, "dti_warning"),
            dti_limit=parse_money(dti_limit, "dti_limit"),
        )
        return ok_result("generate_purchase_plan", result)
    except (ValueError, TypeError) as exc:
        return error_result("generate_purchase_plan", exc)


# ---------------------------------------------------------------------------
# Tool registration
# ---------------------------------------------------------------------------

calculate_purchase_emi = StructuredTool.from_function(
    func=_calculate_purchase_emi,
    name="calculate_purchase_emi",
    description="Calculate down payment, loan amount, monthly EMI, total repayment, and total interest for a purchase.",
    args_schema=PurchaseEmiInput,
)

check_emi_affordability = StructuredTool.from_function(
    func=_check_emi_affordability,
    name="check_emi_affordability",
    description="Evaluate whether a proposed EMI is manageable relative to monthly income and existing debt.",
    args_schema=EmiAffordabilityInput,
)

check_purchase_affordability = StructuredTool.from_function(
    func=_check_purchase_affordability,
    name="check_purchase_affordability",
    description="Evaluate overall purchase affordability and before/after impact on savings and monthly cash flow.",
    args_schema=PurchaseAffordabilityInput,
)

generate_purchase_plan = StructuredTool.from_function(
    func=_generate_purchase_plan,
    name="generate_purchase_plan",
    description="Generate a complete cash or financed purchase plan including loan breakdown, affordability, and impact.",
    args_schema=GeneratePurchasePlanInput,
)

PURCHASE_TOOLS: List[StructuredTool] = [
    calculate_purchase_emi,
    check_emi_affordability,
    check_purchase_affordability,
    generate_purchase_plan,
]


def get_purchase_tools() -> List[StructuredTool]:
    """Return all purchase StructuredTool instances."""
    return list(PURCHASE_TOOLS)
