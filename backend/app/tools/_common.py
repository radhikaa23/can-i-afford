"""
Shared utilities for the TaskPilot Finance AI tool layer.

Provides:
- JSON-serializable conversion preserving Decimal precision as strings.
- Consistent structured tool response envelopes.
- Safe monetary input validation (Decimal | str | int; rejects float/bool).
- FinancialRepository Protocol for injected data access with bound user_id.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Mapping, Optional, Protocol, Union

MoneyInput = Union[Decimal, str, int]


# ---------------------------------------------------------------------------
# Repository contract (injected by caller/app layer; no DB imports here)
# ---------------------------------------------------------------------------

class FinancialRepository(Protocol):
    """Protocol for read-only financial data access scoped by user_id.

    Concrete implementations (e.g. SQLAlchemy/PostgreSQL repositories) are
    injected into tool factories together with the authenticated `user_id`,
    so the LLM can never choose or override another user's identity.
    """

    def get_profile(self, user_id: str) -> Optional[Dict[str, Any]]:
        """Return the user's financial profile dict, or None if missing."""
        ...

    def get_budgets(
        self,
        user_id: str,
        *,
        period: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Return budget allocation dicts for the user."""
        ...

    def get_expenses(
        self,
        user_id: str,
        *,
        period: Optional[str] = None,
        period_start: Optional[str] = None,
        period_end: Optional[str] = None,
        category: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Return expense/income transaction dicts for the user."""
        ...

    def get_expense_by_id(
        self,
        user_id: str,
        expense_id: str,
    ) -> Optional[Dict[str, Any]]:
        """Return a single expense dict owned by `user_id`, or None."""
        ...

    def get_goals(
        self,
        user_id: str,
        *,
        status: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Return financial goal dicts for the user."""
        ...


# ---------------------------------------------------------------------------
# Validation and serialization helpers
# ---------------------------------------------------------------------------

def parse_money(value: Any, field_name: str = "value") -> Decimal:
    """Convert Decimal, str, or int to Decimal; reject float and bool."""
    if isinstance(value, bool):
        raise TypeError(f"{field_name} must be a numeric value, not bool")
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
        cleaned = value.strip()
        if not cleaned:
            raise ValueError(f"{field_name} must not be empty")
        try:
            return Decimal(cleaned)
        except InvalidOperation as exc:
            raise ValueError(
                f"{field_name} must be a valid numeric string, got {value!r}"
            ) from exc
    raise TypeError(
        f"{field_name} must be Decimal, str, or int, got {type(value).__name__}"
    )


def require_user_id(user_id: str) -> str:
    """Ensure a trusted, non-empty authenticated user_id is bound."""
    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError("Authenticated user_id must be a non-empty string")
    return user_id.strip()


def serialize_value(obj: Any) -> Any:
    """Recursively convert Decimal and date/datetime objects to JSON-safe strings."""
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, Mapping):
        return {str(k): serialize_value(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [serialize_value(item) for item in obj]
    return obj


def ok_result(
    tool_name: str,
    data: Any,
    *,
    requires_approval: bool = False,
) -> Dict[str, Any]:
    """Build a consistent successful tool output envelope."""
    payload: Dict[str, Any] = {
        "ok": True,
        "tool": tool_name,
        "data": serialize_value(data),
        "error": None,
    }
    if requires_approval:
        payload["requires_approval"] = True
    return payload


def error_result(tool_name: str, error: Exception | str) -> Dict[str, Any]:
    """Build a consistent failed tool output envelope."""
    return {
        "ok": False,
        "tool": tool_name,
        "data": None,
        "error": str(error),
    }
