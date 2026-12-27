"""
Expense tools for TaskPilot Finance AI.

Read tools query the injected FinancialRepository scoped to the authenticated
`user_id`. Mutating tools (`add_expense`, `update_expense`) validate inputs,
verify ownership on updates, and return structured approval proposals rather
than writing directly to a database — preserving the approval workflow.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.tools._common import (
    FinancialRepository,
    MoneyInput,
    error_result,
    ok_result,
    parse_money,
    require_user_id,
)


# ---------------------------------------------------------------------------
# Input schemas
# ---------------------------------------------------------------------------

class RecentExpensesInput(BaseModel):
    limit: int = Field(default=10, ge=1, le=200, description="Max number of expenses to return.")
    period: Optional[str] = Field(default=None)
    period_start: Optional[str] = Field(default=None)
    period_end: Optional[str] = Field(default=None)


class ExpensesByCategoryInput(BaseModel):
    category: str = Field(..., min_length=1, description="Expense category to filter by.")
    period: Optional[str] = Field(default=None)
    period_start: Optional[str] = Field(default=None)
    period_end: Optional[str] = Field(default=None)
    limit: int = Field(default=50, ge=1, le=200)


class AddExpenseInput(BaseModel):
    amount: MoneyInput = Field(..., description="Transaction amount (must be positive).")
    category: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    transaction_type: Literal["income", "expense"] = Field(default="expense")
    transaction_date: Optional[str] = Field(
        default=None, description="ISO-8601 date (defaults to today)."
    )


class UpdateExpenseInput(BaseModel):
    expense_id: str = Field(..., min_length=1, description="ID of the expense to update.")
    amount: Optional[MoneyInput] = Field(default=None)
    category: Optional[str] = Field(default=None)
    description: Optional[str] = Field(default=None)
    transaction_type: Optional[Literal["income", "expense"]] = Field(default=None)
    transaction_date: Optional[str] = Field(default=None)


# ---------------------------------------------------------------------------
# Tool factory (user_id is bound; never exposed to the LLM)
# ---------------------------------------------------------------------------

def create_expense_tools(
    repository: FinancialRepository,
    user_id: str,
) -> List[StructuredTool]:
    """Create expense read and approval-proposal tools bound to a user."""
    bound_user_id = require_user_id(user_id)

    def _get_recent_expenses(
        limit: int = 10,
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
                limit=limit,
            )
            return ok_result("get_recent_expenses", expenses)
        except (ValueError, TypeError, RuntimeError) as exc:
            return error_result("get_recent_expenses", exc)

    def _get_expenses_by_category(
        category: str,
        period: Optional[str] = None,
        period_start: Optional[str] = None,
        period_end: Optional[str] = None,
        limit: int = 50,
    ) -> Dict[str, Any]:
        try:
            cleaned_category = category.strip()
            if not cleaned_category:
                raise ValueError("category must not be empty")
            expenses = repository.get_expenses(
                bound_user_id,
                period=period,
                period_start=period_start,
                period_end=period_end,
                category=cleaned_category,
                limit=limit,
            )
            return ok_result("get_expenses_by_category", expenses)
        except (ValueError, TypeError, RuntimeError) as exc:
            return error_result("get_expenses_by_category", exc)

    def _add_expense(
        amount: MoneyInput,
        category: str,
        description: str,
        transaction_type: Literal["income", "expense"] = "expense",
        transaction_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        try:
            amount_d = parse_money(amount, "amount")
            if amount_d <= 0:
                raise ValueError(f"amount must be positive, got {amount_d}")
            cleaned_category = category.strip()
            cleaned_description = description.strip()
            if not cleaned_category:
                raise ValueError("category must not be empty")
            if not cleaned_description:
                raise ValueError("description must not be empty")

            txn_date = transaction_date.strip() if transaction_date else date.today().isoformat()
            proposal_data = {
                "user_id": bound_user_id,
                "transaction_type": transaction_type,
                "amount": str(amount_d.quantize(Decimal("0.01"))),
                "category": cleaned_category,
                "description": cleaned_description,
                "transaction_date": txn_date,
            }
            return ok_result(
                "add_expense",
                {
                    "action_type": "add_expense",
                    "proposal_data": proposal_data,
                    "summary": (
                        f"Add {transaction_type} of {proposal_data['amount']} "
                        f"in '{cleaned_category}' on {txn_date}."
                    ),
                },
                requires_approval=True,
            )
        except (ValueError, TypeError) as exc:
            return error_result("add_expense", exc)

    def _update_expense(
        expense_id: str,
        amount: Optional[MoneyInput] = None,
        category: Optional[str] = None,
        description: Optional[str] = None,
        transaction_type: Optional[Literal["income", "expense"]] = None,
        transaction_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        try:
            cleaned_id = expense_id.strip()
            if not cleaned_id:
                raise ValueError("expense_id must not be empty")

            existing = repository.get_expense_by_id(bound_user_id, cleaned_id)
            if existing is None:
                raise ValueError(
                    f"Expense '{cleaned_id}' was not found for the authenticated user."
                )

            updates: Dict[str, Any] = {}
            if amount is not None:
                amount_d = parse_money(amount, "amount")
                if amount_d <= 0:
                    raise ValueError(f"amount must be positive, got {amount_d}")
                updates["amount"] = str(amount_d.quantize(Decimal("0.01")))
            if category is not None:
                cleaned_category = category.strip()
                if not cleaned_category:
                    raise ValueError("category must not be empty")
                updates["category"] = cleaned_category
            if description is not None:
                cleaned_description = description.strip()
                if not cleaned_description:
                    raise ValueError("description must not be empty")
                updates["description"] = cleaned_description
            if transaction_type is not None:
                updates["transaction_type"] = transaction_type
            if transaction_date is not None:
                cleaned_date = transaction_date.strip()
                if not cleaned_date:
                    raise ValueError("transaction_date must not be empty")
                updates["transaction_date"] = cleaned_date

            if not updates:
                raise ValueError("Provide at least one field to update.")

            proposal_data = {
                "user_id": bound_user_id,
                "expense_id": cleaned_id,
                "current": existing,
                "updates": updates,
            }
            return ok_result(
                "update_expense",
                {
                    "action_type": "update_expense",
                    "proposal_data": proposal_data,
                    "summary": f"Update expense '{cleaned_id}' with {sorted(updates.keys())}.",
                },
                requires_approval=True,
            )
        except (ValueError, TypeError, RuntimeError) as exc:
            return error_result("update_expense", exc)

    return [
        StructuredTool.from_function(
            func=_get_recent_expenses,
            name="get_recent_expenses",
            description="Retrieve the authenticated user's most recent expenses.",
            args_schema=RecentExpensesInput,
        ),
        StructuredTool.from_function(
            func=_get_expenses_by_category,
            name="get_expenses_by_category",
            description="Retrieve expenses for a specific category.",
            args_schema=ExpensesByCategoryInput,
        ),
        StructuredTool.from_function(
            func=_add_expense,
            name="add_expense",
            description="Propose adding a new expense or income transaction (requires user approval).",
            args_schema=AddExpenseInput,
        ),
        StructuredTool.from_function(
            func=_update_expense,
            name="update_expense",
            description="Propose updating an existing expense owned by the user (requires user approval).",
            args_schema=UpdateExpenseInput,
        ),
    ]
