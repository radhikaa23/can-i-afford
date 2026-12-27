"""
Context tools for TaskPilot Finance AI.

Provides selective read-only retrieval of user profile, financial context,
and active goals through an injected FinancialRepository with the
authenticated `user_id` bound in the closure.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.tools._common import (
    FinancialRepository,
    error_result,
    ok_result,
    require_user_id,
)


# ---------------------------------------------------------------------------
# Input schemas
# ---------------------------------------------------------------------------

class EmptyInput(BaseModel):
    pass


class FinancialContextInput(BaseModel):
    include_profile: bool = Field(default=True, description="Include user profile.")
    include_budgets: bool = Field(default=True, description="Include budgets.")
    include_expenses: bool = Field(
        default=False,
        description="Include expenses (off by default to avoid loading unnecessary data).",
    )
    include_goals: bool = Field(default=True, description="Include active goals.")
    period: Optional[str] = Field(default=None, description="Optional YYYY-MM filter for budgets/expenses.")


# ---------------------------------------------------------------------------
# Tool factory (user_id is bound; never exposed to the LLM)
# ---------------------------------------------------------------------------

def create_context_tools(
    repository: FinancialRepository,
    user_id: str,
) -> List[StructuredTool]:
    """Create context-retrieval tools bound to an authenticated user."""
    bound_user_id = require_user_id(user_id)

    def _get_user_profile() -> Dict[str, Any]:
        try:
            profile = repository.get_profile(bound_user_id)
            if profile is None:
                return ok_result("get_user_profile", None)
            return ok_result("get_user_profile", profile)
        except (ValueError, TypeError, RuntimeError) as exc:
            return error_result("get_user_profile", exc)

    def _get_financial_context(
        include_profile: bool = True,
        include_budgets: bool = True,
        include_expenses: bool = False,
        include_goals: bool = True,
        period: Optional[str] = None,
    ) -> Dict[str, Any]:
        try:
            context: Dict[str, Any] = {}
            if include_profile:
                context["profile"] = repository.get_profile(bound_user_id)
            if include_budgets:
                context["budgets"] = repository.get_budgets(bound_user_id, period=period)
            if include_expenses:
                context["expenses"] = repository.get_expenses(bound_user_id, period=period)
            if include_goals:
                context["goals"] = repository.get_goals(bound_user_id, status="active")
            return ok_result("get_financial_context", context)
        except (ValueError, TypeError, RuntimeError) as exc:
            return error_result("get_financial_context", exc)

    def _get_active_goals() -> Dict[str, Any]:
        try:
            goals = repository.get_goals(bound_user_id, status="active")
            return ok_result("get_active_goals", goals)
        except (ValueError, TypeError, RuntimeError) as exc:
            return error_result("get_active_goals", exc)

    return [
        StructuredTool.from_function(
            func=_get_user_profile,
            name="get_user_profile",
            description="Retrieve the authenticated user's financial profile (income, currency).",
            args_schema=EmptyInput,
        ),
        StructuredTool.from_function(
            func=_get_financial_context,
            name="get_financial_context",
            description="Retrieve only the requested sections of the user's financial context.",
            args_schema=FinancialContextInput,
        ),
        StructuredTool.from_function(
            func=_get_active_goals,
            name="get_active_goals",
            description="Retrieve the authenticated user's active financial goals.",
            args_schema=EmptyInput,
        ),
    ]
