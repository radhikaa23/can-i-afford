"""SQLAlchemy implementation of the AI layer's read-only finance contract."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.budget import Budget
from app.models.expense import Expense
from app.models.goal import Goal
from app.models.profile import Profile
from app.tools._common import FinancialRepository, serialize_value


class SqlAlchemyFinancialRepository(FinancialRepository):
    """Read-only, authenticated-user-scoped finance data access.

    The database session must come from ``get_db`` so transaction-local RLS
    claims are set. The constructor also binds this repository to that same
    verified user; Protocol method arguments cannot switch it to another user.
    """

    def __init__(self, db: Session, authenticated_user_id: UUID | str) -> None:
        self._db = db
        self._user_id = self._parse_user_id(authenticated_user_id)

        session_user_id = db.info.get("auth_user_id")
        if session_user_id is None:
            raise ValueError("Repository requires an authenticated database session.")
        if self._parse_user_id(session_user_id) != self._user_id:
            raise ValueError("Repository user must match the authenticated database session.")

    @staticmethod
    def _parse_user_id(value: UUID | str) -> UUID:
        try:
            return value if isinstance(value, UUID) else UUID(str(value))
        except (ValueError, TypeError, AttributeError):
            raise ValueError("user_id must be a valid UUID.") from None

    def _assert_bound_user(self, user_id: str) -> UUID:
        requested_user_id = self._parse_user_id(user_id)
        if requested_user_id != self._user_id:
            raise PermissionError("Repository is bound to a different authenticated user.")
        return self._user_id

    @staticmethod
    def _dict(model: Any, fields: tuple[str, ...]) -> dict[str, Any]:
        values = {field: getattr(model, field) for field in fields}
        return {
            key: str(value) if isinstance(value, UUID) else serialize_value(value)
            for key, value in values.items()
        }

    def get_profile(self, user_id: str) -> dict[str, Any] | None:
        bound_id = self._assert_bound_user(user_id)
        profile = self._db.query(Profile).filter(Profile.user_id == bound_id).one_or_none()
        if profile is None:
            return None
        return self._dict(profile, ("id", "user_id", "name", "monthly_income", "currency", "created_at"))

    def get_budgets(self, user_id: str, *, period: str | None = None) -> list[dict[str, Any]]:
        bound_id = self._assert_bound_user(user_id)
        query = self._db.query(Budget).filter(Budget.user_id == bound_id)
        if period:
            cleaned_period = period.strip().lower()
            if cleaned_period in {"weekly", "monthly"}:
                query = query.filter(func.lower(Budget.period) == cleaned_period)
            else:
                start, end = self._month_bounds(period)
                query = query.filter(Budget.start_date <= end, Budget.end_date >= start)
        return [
            self._dict(budget, ("id", "user_id", "category", "budget_amount", "period", "start_date", "end_date", "created_at"))
            for budget in query.order_by(Budget.start_date.desc(), Budget.category.asc()).all()
        ]

    def get_expenses(
        self,
        user_id: str,
        *,
        period: str | None = None,
        period_start: str | None = None,
        period_end: str | None = None,
        category: str | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        bound_id = self._assert_bound_user(user_id)
        query = self._db.query(Expense).filter(Expense.user_id == bound_id)

        if period:
            month_start, month_end = self._month_bounds(period)
            query = query.filter(Expense.transaction_date >= month_start, Expense.transaction_date <= month_end)

        start = self._parse_optional_date(period_start, "period_start")
        end = self._parse_optional_date(period_end, "period_end")
        if start is not None and end is not None and end < start:
            raise ValueError("period_end must be on or after period_start.")
        if start is not None:
            query = query.filter(Expense.transaction_date >= start)
        if end is not None:
            query = query.filter(Expense.transaction_date <= end)

        if category is not None:
            cleaned_category = category.strip()
            if not cleaned_category:
                raise ValueError("category must not be empty.")
            query = query.filter(func.lower(Expense.category) == cleaned_category.lower())

        query = query.order_by(Expense.transaction_date.desc(), Expense.created_at.desc())
        if limit is not None:
            if limit < 1:
                raise ValueError("limit must be greater than zero.")
            query = query.limit(min(limit, 500))

        return [
            self._dict(expense, ("id", "user_id", "transaction_type", "amount", "category", "description", "transaction_date", "created_at"))
            for expense in query.all()
        ]

    def get_expense_by_id(self, user_id: str, expense_id: str) -> dict[str, Any] | None:
        bound_id = self._assert_bound_user(user_id)
        try:
            parsed_expense_id = UUID(expense_id)
        except (ValueError, TypeError, AttributeError):
            return None
        expense = (
            self._db.query(Expense)
            .filter(Expense.id == parsed_expense_id, Expense.user_id == bound_id)
            .one_or_none()
        )
        if expense is None:
            return None
        return self._dict(expense, ("id", "user_id", "transaction_type", "amount", "category", "description", "transaction_date", "created_at"))

    def get_goals(self, user_id: str, *, status: str | None = None) -> list[dict[str, Any]]:
        bound_id = self._assert_bound_user(user_id)
        query = self._db.query(Goal).filter(Goal.user_id == bound_id)
        if status is not None:
            cleaned_status = status.strip().lower()
            if cleaned_status not in {"active", "completed", "paused"}:
                raise ValueError("status must be active, completed, or paused.")
            query = query.filter(func.lower(Goal.status) == cleaned_status)
        return [
            self._dict(goal, ("id", "user_id", "title", "target_amount", "current_amount", "deadline", "status", "created_at"))
            for goal in query.order_by(Goal.created_at.desc()).all()
        ]

    @staticmethod
    def _parse_optional_date(value: str | None, field_name: str) -> date | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError(f"{field_name} must be an ISO date.")
        try:
            return date.fromisoformat(cleaned)
        except ValueError:
            try:
                return datetime.fromisoformat(cleaned.replace("Z", "+00:00")).date()
            except ValueError:
                raise ValueError(f"{field_name} must be an ISO date.") from None

    @classmethod
    def _month_bounds(cls, period: str) -> tuple[date, date]:
        if not isinstance(period, str):
            raise ValueError("period must be a YYYY-MM month or a budget period.")
        cleaned = period.strip()
        try:
            month_start = date.fromisoformat(f"{cleaned}-01")
        except ValueError:
            raise ValueError("period must be a YYYY-MM month or a budget period.") from None
        if len(cleaned) != 7:
            raise ValueError("period must be a YYYY-MM month or a budget period.")
        if month_start.month == 12:
            next_month = date(month_start.year + 1, 1, 1)
        else:
            next_month = date(month_start.year, month_start.month + 1, 1)
        return month_start, date.fromordinal(next_month.toordinal() - 1)

