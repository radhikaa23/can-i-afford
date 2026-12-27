"""
Goal Engine for TaskPilot Finance AI.

Deterministic financial business-logic module for savings goal tracking,
timelines, shortfalls, and delay analysis. All monetary calculations use
Python's Decimal type. No floats, no database access, no API calls, and no
LLM / LangChain / LangGraph dependencies.
"""

from __future__ import annotations

import calendar
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_DOWN
from typing import Any, Dict, List, Literal, Optional, TypedDict, Union

from app.finance.calculations import (
    _require_non_negative,
    _require_positive,
    _round_money,
    _to_decimal,
    add_money,
    calculate_goal_delay as _calc_goal_delay,
    calculate_goal_progress as _calc_goal_progress,
    calculate_goal_shortfall as _calc_goal_shortfall,
    calculate_months_to_goal as _calc_months_to_goal,
    calculate_required_monthly_saving as _calc_required_monthly_saving,
)


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------

Numeric = Union[Decimal, str, int]
DateInput = Union[date, datetime, str]


class GoalTimelineResult(TypedDict):
    months_required: Optional[int]
    estimated_completion_date: Optional[str]
    is_completed: bool
    is_achievable: bool
    remaining_amount: Decimal


class GoalDelayResult(TypedDict):
    baseline_months: int
    delayed_months: int
    delay_months: int
    baseline_completion_date: Optional[str]
    delayed_completion_date: Optional[str]


PriorityLevel = Literal["critical", "high", "medium", "low"]

PRIORITY_BASE_SCORES: Dict[str, int] = {
    "critical": 80,
    "high": 60,
    "medium": 40,
    "low": 20,
}


class GoalFeasibilityResult(TypedDict):
    feasible: bool
    status: Literal["completed", "feasible", "tight", "infeasible", "overdue"]
    remaining_amount: Decimal
    required_monthly_saving: Optional[Decimal]
    available_monthly_savings: Decimal
    monthly_gap: Decimal
    monthly_surplus: Decimal
    months_remaining: Optional[int]
    projected_months: Optional[int]
    warnings: List[str]


class GoalPriorityResult(TypedDict):
    goal_id: Optional[str]
    name: str
    priority_level: PriorityLevel
    priority_score: int
    remaining_amount: Decimal
    months_remaining: Optional[int]
    is_overdue: bool
    reasons: List[str]


class GoalAllocationItem(TypedDict):
    goal_id: Optional[str]
    name: str
    priority_level: PriorityLevel
    priority_score: int
    required_monthly_saving: Decimal
    allocated_monthly_saving: Decimal
    monthly_shortfall: Decimal
    fully_funded: bool
    status: Literal[
        "completed",
        "fully_funded",
        "partially_funded",
        "unfunded",
        "overdue",
    ]


class GoalDistributionResult(TypedDict):
    available_monthly_savings: Decimal
    total_required_monthly: Decimal
    total_allocated_monthly: Decimal
    unallocated_monthly_savings: Decimal
    total_monthly_shortfall: Decimal
    feasible: bool
    allocation_strategy: Literal["priority", "proportional"]
    allocations: List[GoalAllocationItem]
    warnings: List[str]


class GoalTemplatePlan(TypedDict):
    template_id: str
    name: str
    target_amount: Decimal
    current_savings: Decimal
    remaining_amount: Decimal
    progress_pct: Decimal
    target_date: Optional[str]
    required_monthly_saving: Optional[Decimal]
    feasibility: Optional[GoalFeasibilityResult]
    cost_breakdown: Dict[str, Decimal]
    assumptions: Dict[str, Any]
    warnings: List[str]


class GoalTemplateDefinition(TypedDict):
    template_id: str
    title: str
    description: str
    required_fields: List[str]
    optional_fields: List[str]


class GoalAlert(TypedDict):
    alert_id: str
    alert_type: Literal[
        "goal_completed",
        "deadline_passed",
        "deadline_approaching",
        "goal_infeasible",
        "behind_schedule",
        "required_saving_increased",
    ]
    severity: Literal["info", "warning", "critical"]
    goal_id: Optional[str]
    goal_name: str
    message: str
    amount: Optional[Decimal]
    threshold: Optional[Decimal]
    created_at: str


class GoalSummary(TypedDict):
    goal_id: Optional[str]
    name: str
    target_amount: Decimal
    current_savings: Decimal
    remaining_amount: Decimal
    completion_percentage: Decimal
    target_date: Optional[str]
    required_monthly_saving: Optional[Decimal]
    feasibility_status: Literal[
        "completed",
        "feasible",
        "tight",
        "infeasible",
        "overdue",
        "unknown",
    ]
    is_completed: bool
    alerts: List[GoalAlert]
    warnings: List[str]


GOAL_TEMPLATE_DEFINITIONS: Dict[str, GoalTemplateDefinition] = {
    "vehicle_purchase": GoalTemplateDefinition(
        template_id="vehicle_purchase",
        title="Vehicle Purchase",
        description="Plan savings for a bike, scooter, or car (cash or financing upfront cost; no EMI).",
        required_fields=["vehicle_name", "estimated_price"],
        optional_fields=[
            "current_savings",
            "target_date",
            "purchase_method",
            "down_payment_pct",
            "insurance_cost",
            "registration_cost",
            "accessory_cost",
            "available_monthly_savings",
            "as_of_date",
        ],
    ),
    "gadget_purchase": GoalTemplateDefinition(
        template_id="gadget_purchase",
        title="Gadget Purchase",
        description="Plan savings for electronics such as a laptop, smartphone, PC, or camera.",
        required_fields=["product_name", "estimated_price"],
        optional_fields=[
            "current_savings",
            "target_date",
            "accessories_cost",
            "additional_costs",
            "available_monthly_savings",
            "as_of_date",
        ],
    ),
    "emergency_fund": GoalTemplateDefinition(
        template_id="emergency_fund",
        title="Emergency Fund",
        description="Build a configurable safety net covering a user-selected number of months of essential expenses.",
        required_fields=["monthly_essential_expenses", "coverage_months"],
        optional_fields=[
            "current_savings",
            "target_date",
            "name",
            "available_monthly_savings",
            "as_of_date",
        ],
    ),
    "travel_experience": GoalTemplateDefinition(
        template_id="travel_experience",
        title="Travel and Experience",
        description="Save for a trip, vacation, event, or personal experience.",
        required_fields=["experience_name", "estimated_total_cost"],
        optional_fields=[
            "current_savings",
            "target_date",
            "additional_expenses",
            "available_monthly_savings",
            "as_of_date",
        ],
    ),
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_iso_date(value: DateInput, field_name: str = "date") -> date:
    """Parse a date, datetime, or ISO-8601 'YYYY-MM-DD' string into a date."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            raise ValueError(f"{field_name} must not be empty")
        try:
            return datetime.strptime(raw, "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValueError(
                f"{field_name} must be in 'YYYY-MM-DD' format, got {value!r}"
            ) from exc
    raise TypeError(
        f"{field_name} must be a date or ISO-8601 string, got {type(value).__name__}"
    )


def _months_between(start_date: date, target_date: date) -> int:
    """Calculate whole calendar months from start_date to target_date.

    Returns a negative value when target_date is before start_date.
    """
    if target_date < start_date:
        months = (target_date.year - start_date.year) * 12 + (
            target_date.month - start_date.month
        )
        return months if months < 0 else -1

    months = (target_date.year - start_date.year) * 12 + (
        target_date.month - start_date.month
    )
    if target_date.day < start_date.day:
        months -= 1
    return max(0, months)


def _add_months(start_date: date, months: int) -> date:
    """Add a non-negative number of calendar months to start_date safely."""
    if months < 0:
        raise ValueError("months must be non-negative")
    total_months = (start_date.month - 1) + months
    year = start_date.year + total_months // 12
    month = total_months % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(start_date.day, last_day))


# ---------------------------------------------------------------------------
# Step 2: Core Goal Calculations
# ---------------------------------------------------------------------------

def calculate_goal_progress(
    current_amount: Numeric,
    target_amount: Numeric,
) -> Decimal:
    """Calculate goal completion percentage: (current / target) * 100.

    Reuses calculations.calculate_goal_progress. Rejects zero/negative target
    amounts and float inputs. Values above 100% are preserved when over-funded.
    """
    return _calc_goal_progress(current_amount, target_amount)


def calculate_goal_remaining(
    target_amount: Numeric,
    current_amount: Numeric,
) -> Decimal:
    """Calculate remaining amount needed to reach a goal: max(0, target - current).

    Returns Decimal("0.00") when the goal is already completed or over-funded.
    """
    return _calc_goal_shortfall(target_amount, current_amount)


def calculate_goal_shortfall(
    target_amount: Numeric,
    current_amount: Numeric,
    planned_contribution: Optional[Numeric] = None,
) -> Decimal:
    """Calculate the funding shortfall for a goal.

    When planned_contribution is omitted, returns max(0, target - current)
    using calculations.calculate_goal_shortfall. When provided, returns
    max(0, remaining - planned_contribution).
    """
    remaining = _calc_goal_shortfall(target_amount, current_amount)
    if planned_contribution is None:
        return remaining

    planned_d = _require_non_negative(
        _to_decimal(planned_contribution, "planned_contribution"),
        "planned_contribution",
    )
    shortfall = remaining - planned_d
    if shortfall < 0:
        return Decimal("0.00")
    return _round_money(shortfall)


def calculate_required_monthly_saving(
    target_amount: Numeric,
    current_amount: Numeric,
    months: Optional[int] = None,
    target_date: Optional[DateInput] = None,
    as_of_date: Optional[DateInput] = None,
) -> Decimal:
    """Calculate monthly savings required to reach a goal by a deadline.

    Provide exactly one of `months` or `target_date`.
    - Returns Decimal("0.00") if current_amount >= target_amount.
    - Raises ValueError if target_date is in the past for an incomplete goal.
    - If target_date is today or later within the same month (0 full months left),
      returns the full remaining amount required within the current month.
    """
    target_d = _require_non_negative(
        _to_decimal(target_amount, "target_amount"), "target_amount"
    )
    current_d = _require_non_negative(
        _to_decimal(current_amount, "current_amount"), "current_amount"
    )

    if (months is None) == (target_date is None):
        raise ValueError("Provide exactly one of 'months' or 'target_date'.")

    if current_d >= target_d:
        # Still validate date/months inputs when supplied
        if months is not None and (isinstance(months, bool) or months <= 0):
            raise ValueError("months must be a positive integer")
        if target_date is not None:
            _parse_iso_date(target_date, "target_date")
        if as_of_date is not None:
            _parse_iso_date(as_of_date, "as_of_date")
        return Decimal("0.00")

    if months is not None:
        if isinstance(months, bool) or not isinstance(months, int) or months <= 0:
            raise ValueError("months must be a positive integer")
        return _calc_required_monthly_saving(target_d, current_d, months)

    target_dt = _parse_iso_date(target_date, "target_date")  # type: ignore[arg-type]
    as_of_dt = (
        _parse_iso_date(as_of_date, "as_of_date")
        if as_of_date is not None
        else date.today()
    )

    if target_dt < as_of_dt:
        raise ValueError(
            f"target_date ({target_dt.isoformat()}) is in the past relative to "
            f"as_of_date ({as_of_dt.isoformat()})."
        )

    remaining_months = _months_between(as_of_dt, target_dt)
    if remaining_months == 0:
        return _round_money(target_d - current_d)

    return _calc_required_monthly_saving(target_d, current_d, remaining_months)


def calculate_goal_timeline(
    monthly_savings: Numeric,
    target_amount: Numeric,
    current_amount: Numeric = Decimal("0"),
    start_date: Optional[DateInput] = None,
) -> GoalTimelineResult:
    """Calculate the number of months and estimated date to reach a goal.

    Handles already-completed goals (0 months) and zero/negative monthly savings
    (unachievable when remaining > 0) without raising division-by-zero errors.
    """
    monthly_d = _to_decimal(monthly_savings, "monthly_savings")
    target_d = _require_non_negative(
        _to_decimal(target_amount, "target_amount"), "target_amount"
    )
    current_d = _require_non_negative(
        _to_decimal(current_amount, "current_amount"), "current_amount"
    )
    start_dt = (
        _parse_iso_date(start_date, "start_date")
        if start_date is not None
        else date.today()
    )

    remaining = _calc_goal_shortfall(target_d, current_d)
    if remaining == 0:
        return GoalTimelineResult(
            months_required=0,
            estimated_completion_date=start_dt.isoformat(),
            is_completed=True,
            is_achievable=True,
            remaining_amount=Decimal("0.00"),
        )

    if monthly_d <= 0:
        return GoalTimelineResult(
            months_required=None,
            estimated_completion_date=None,
            is_completed=False,
            is_achievable=False,
            remaining_amount=remaining,
        )

    months = _calc_months_to_goal(monthly_d, target_d, current_d)
    completion_dt = _add_months(start_dt, months)

    return GoalTimelineResult(
        months_required=months,
        estimated_completion_date=completion_dt.isoformat(),
        is_completed=False,
        is_achievable=True,
        remaining_amount=remaining,
    )


def calculate_goal_delay(
    monthly_savings: Numeric,
    target_amount: Numeric,
    current_amount: Numeric,
    purchase_cost: Numeric,
    start_date: Optional[DateInput] = None,
) -> GoalDelayResult:
    """Calculate how much a purchase or withdrawal delays reaching a goal.

    Reuses calculations.calculate_months_to_goal and calculate_goal_delay.
    """
    monthly_d = _to_decimal(monthly_savings, "monthly_savings")
    target_d = _require_non_negative(
        _to_decimal(target_amount, "target_amount"), "target_amount"
    )
    current_d = _require_non_negative(
        _to_decimal(current_amount, "current_amount"), "current_amount"
    )
    cost_d = _require_non_negative(
        _to_decimal(purchase_cost, "purchase_cost"), "purchase_cost"
    )
    start_dt = (
        _parse_iso_date(start_date, "start_date")
        if start_date is not None
        else date.today()
    )

    baseline_months = _calc_months_to_goal(monthly_d, target_d, current_d)
    delay_months = _calc_goal_delay(monthly_d, target_d, current_d, cost_d)
    delayed_months = baseline_months + delay_months

    return GoalDelayResult(
        baseline_months=baseline_months,
        delayed_months=delayed_months,
        delay_months=delay_months,
        baseline_completion_date=_add_months(start_dt, baseline_months).isoformat(),
        delayed_completion_date=_add_months(start_dt, delayed_months).isoformat(),
    )


# ---------------------------------------------------------------------------
# Step 3: Goal Feasibility and Prioritisation
# ---------------------------------------------------------------------------

def evaluate_goal_feasibility(
    target_amount: Numeric,
    current_amount: Numeric,
    available_monthly_savings: Numeric,
    months: Optional[int] = None,
    target_date: Optional[DateInput] = None,
    as_of_date: Optional[DateInput] = None,
) -> GoalFeasibilityResult:
    """Evaluate whether a single goal is feasible given monthly savings.

    Checks completion, past deadlines, and monthly savings capacity against the
    required monthly saving. Never assumes affordability.
    """
    target_d = _require_non_negative(
        _to_decimal(target_amount, "target_amount"), "target_amount"
    )
    current_d = _require_non_negative(
        _to_decimal(current_amount, "current_amount"), "current_amount"
    )
    available_d = _require_non_negative(
        _to_decimal(available_monthly_savings, "available_monthly_savings"),
        "available_monthly_savings",
    )

    if months is not None and target_date is not None:
        raise ValueError("Provide at most one of 'months' or 'target_date'.")

    remaining = calculate_goal_remaining(target_d, current_d)
    as_of_dt = (
        _parse_iso_date(as_of_date, "as_of_date")
        if as_of_date is not None
        else date.today()
    )

    warnings: List[str] = []

    if remaining == 0:
        return GoalFeasibilityResult(
            feasible=True,
            status="completed",
            remaining_amount=Decimal("0.00"),
            required_monthly_saving=Decimal("0.00"),
            available_monthly_savings=_round_money(available_d),
            monthly_gap=Decimal("0.00"),
            monthly_surplus=_round_money(available_d),
            months_remaining=0,
            projected_months=0,
            warnings=warnings,
        )

    timeline = calculate_goal_timeline(
        monthly_savings=available_d,
        target_amount=target_d,
        current_amount=current_d,
        start_date=as_of_dt,
    )

    if months is None and target_date is None:
        feasible = available_d > 0
        if not feasible:
            warnings.append(
                "Available monthly savings is zero; goal cannot be reached without contributions."
            )
        return GoalFeasibilityResult(
            feasible=feasible,
            status="feasible" if feasible else "infeasible",
            remaining_amount=remaining,
            required_monthly_saving=None,
            available_monthly_savings=_round_money(available_d),
            monthly_gap=Decimal("0.00"),
            monthly_surplus=_round_money(available_d),
            months_remaining=None,
            projected_months=timeline["months_required"],
            warnings=warnings,
        )

    if target_date is not None:
        target_dt = _parse_iso_date(target_date, "target_date")
        months_remaining = _months_between(as_of_dt, target_dt)
        if target_dt < as_of_dt:
            warnings.append(
                f"Goal deadline ({target_dt.isoformat()}) has already passed."
            )
            return GoalFeasibilityResult(
                feasible=False,
                status="overdue",
                remaining_amount=remaining,
                required_monthly_saving=None,
                available_monthly_savings=_round_money(available_d),
                monthly_gap=Decimal("0.00"),
                monthly_surplus=Decimal("0.00"),
                months_remaining=months_remaining,
                projected_months=timeline["months_required"],
                warnings=warnings,
            )
        required = calculate_required_monthly_saving(
            target_amount=target_d,
            current_amount=current_d,
            target_date=target_dt,
            as_of_date=as_of_dt,
        )
    else:
        if isinstance(months, bool) or not isinstance(months, int) or months <= 0:
            raise ValueError("months must be a positive integer")
        months_remaining = months
        required = calculate_required_monthly_saving(
            target_amount=target_d,
            current_amount=current_d,
            months=months,
        )

    if available_d >= required:
        surplus = _round_money(available_d - required)
        status: Literal["completed", "feasible", "tight", "infeasible", "overdue"] = (
            "tight" if surplus == 0 else "feasible"
        )
        if status == "tight":
            warnings.append(
                "Available monthly savings exactly matches the required amount with no buffer."
            )
        return GoalFeasibilityResult(
            feasible=True,
            status=status,
            remaining_amount=remaining,
            required_monthly_saving=required,
            available_monthly_savings=_round_money(available_d),
            monthly_gap=Decimal("0.00"),
            monthly_surplus=surplus,
            months_remaining=months_remaining,
            projected_months=timeline["months_required"],
            warnings=warnings,
        )

    gap = _round_money(required - available_d)
    warnings.append(
        f"Monthly savings shortfall of {gap}: requires {required}/month but "
        f"only { _round_money(available_d) }/month is available."
    )
    return GoalFeasibilityResult(
        feasible=False,
        status="infeasible",
        remaining_amount=remaining,
        required_monthly_saving=required,
        available_monthly_savings=_round_money(available_d),
        monthly_gap=gap,
        monthly_surplus=Decimal("0.00"),
        months_remaining=months_remaining,
        projected_months=timeline["months_required"],
        warnings=warnings,
    )


def evaluate_goal_priority(
    goal: Dict[str, Any],
    as_of_date: Optional[DateInput] = None,
) -> GoalPriorityResult:
    """Compute a deterministic priority score (0-100) for a financial goal.

    Factors:
      - Explicit priority level ('critical', 'high', 'medium', 'low').
      - Emergency fund default uplift when no explicit priority is set.
      - Deadline urgency (overdue, <=3, <=6, <=12, <=24 months).
    """
    if not isinstance(goal, dict):
        raise TypeError("goal must be a dict")

    goal_id = goal.get("goal_id") or goal.get("id")
    name = str(goal.get("name", "Unnamed Goal"))
    target_d = _require_non_negative(
        _to_decimal(goal.get("target_amount", "0"), "target_amount"), "target_amount"
    )
    current_d = _require_non_negative(
        _to_decimal(goal.get("current_amount", "0"), "current_amount"), "current_amount"
    )
    remaining = calculate_goal_remaining(target_d, current_d)

    raw_priority = goal.get("priority")
    goal_type = str(goal.get("goal_type") or goal.get("template_id") or "").lower()
    reasons: List[str] = []

    if raw_priority is None:
        if goal_type == "emergency_fund":
            priority_level: PriorityLevel = "high"
            reasons.append("Emergency fund defaults to high priority.")
        else:
            priority_level = "medium"
    else:
        normalized = str(raw_priority).strip().lower()
        if normalized not in PRIORITY_BASE_SCORES:
            raise ValueError(
                f"Invalid priority '{raw_priority}'. "
                f"Valid values: {sorted(PRIORITY_BASE_SCORES)}"
            )
        priority_level = normalized  # type: ignore[assignment]

    if remaining == 0:
        return GoalPriorityResult(
            goal_id=str(goal_id) if goal_id is not None else None,
            name=name,
            priority_level=priority_level,
            priority_score=0,
            remaining_amount=Decimal("0.00"),
            months_remaining=0,
            is_overdue=False,
            reasons=["Goal is already completed."],
        )

    score = PRIORITY_BASE_SCORES[priority_level]
    reasons.append(f"Base priority '{priority_level}' ({score} pts).")

    months_remaining: Optional[int] = None
    is_overdue = False

    as_of_dt = (
        _parse_iso_date(as_of_date, "as_of_date")
        if as_of_date is not None
        else date.today()
    )

    if goal.get("target_date") is not None:
        target_dt = _parse_iso_date(goal["target_date"], "target_date")
        months_remaining = _months_between(as_of_dt, target_dt)
        if target_dt < as_of_dt:
            is_overdue = True
            score += 25
            reasons.append("Deadline has passed (+25 urgency pts).")
        elif months_remaining <= 3:
            score += 20
            reasons.append("Deadline within 3 months (+20 urgency pts).")
        elif months_remaining <= 6:
            score += 15
            reasons.append("Deadline within 6 months (+15 urgency pts).")
        elif months_remaining <= 12:
            score += 10
            reasons.append("Deadline within 12 months (+10 urgency pts).")
        elif months_remaining <= 24:
            score += 5
            reasons.append("Deadline within 24 months (+5 urgency pts).")
    elif goal.get("months") is not None:
        months_val = goal["months"]
        if isinstance(months_val, bool) or not isinstance(months_val, int) or months_val <= 0:
            raise ValueError("months must be a positive integer")
        months_remaining = months_val
        if months_remaining <= 3:
            score += 20
            reasons.append("Deadline within 3 months (+20 urgency pts).")
        elif months_remaining <= 6:
            score += 15
            reasons.append("Deadline within 6 months (+15 urgency pts).")
        elif months_remaining <= 12:
            score += 10
            reasons.append("Deadline within 12 months (+10 urgency pts).")
        elif months_remaining <= 24:
            score += 5
            reasons.append("Deadline within 24 months (+5 urgency pts).")

    return GoalPriorityResult(
        goal_id=str(goal_id) if goal_id is not None else None,
        name=name,
        priority_level=priority_level,
        priority_score=min(100, score),
        remaining_amount=remaining,
        months_remaining=months_remaining,
        is_overdue=is_overdue,
        reasons=reasons,
    )


def distribute_savings_across_goals(
    available_monthly_savings: Numeric,
    goals: List[Dict[str, Any]],
    as_of_date: Optional[DateInput] = None,
    strategy: Literal["priority", "proportional"] = "priority",
) -> GoalDistributionResult:
    """Distribute available monthly savings across multiple competing goals.

    Never allocates more money than `available_monthly_savings`. Clearly
    identifies shortfalls, overdue goals, and infeasible plans.
    """
    available_d = _round_money(
        _require_non_negative(
            _to_decimal(available_monthly_savings, "available_monthly_savings"),
            "available_monthly_savings",
        )
    )
    if strategy not in ("priority", "proportional"):
        raise ValueError(
            f"strategy must be 'priority' or 'proportional', got {strategy!r}"
        )

    if not goals:
        return GoalDistributionResult(
            available_monthly_savings=available_d,
            total_required_monthly=Decimal("0.00"),
            total_allocated_monthly=Decimal("0.00"),
            unallocated_monthly_savings=available_d,
            total_monthly_shortfall=Decimal("0.00"),
            feasible=True,
            allocation_strategy=strategy,
            allocations=[],
            warnings=[],
        )

    as_of_dt = (
        _parse_iso_date(as_of_date, "as_of_date")
        if as_of_date is not None
        else date.today()
    )

    warnings: List[str] = []
    entries: List[Dict[str, Any]] = []
    has_overdue = False

    for goal in goals:
        prio = evaluate_goal_priority(goal, as_of_date=as_of_dt)
        remaining = prio["remaining_amount"]
        target_d = _require_non_negative(
            _to_decimal(goal.get("target_amount", "0"), "target_amount"), "target_amount"
        )
        current_d = _require_non_negative(
            _to_decimal(goal.get("current_amount", "0"), "current_amount"), "current_amount"
        )

        if remaining == 0:
            required_monthly = Decimal("0.00")
        elif prio["is_overdue"]:
            has_overdue = True
            required_monthly = remaining
            warnings.append(
                f"Goal '{prio['name']}' is overdue; remaining {remaining} is treated as due immediately."
            )
        elif goal.get("target_date") is not None:
            required_monthly = calculate_required_monthly_saving(
                target_amount=target_d,
                current_amount=current_d,
                target_date=goal["target_date"],
                as_of_date=as_of_dt,
            )
        elif goal.get("months") is not None:
            required_monthly = calculate_required_monthly_saving(
                target_amount=target_d,
                current_amount=current_d,
                months=goal["months"],
            )
        else:
            required_monthly = Decimal("0.00")
            warnings.append(
                f"Goal '{prio['name']}' has no target_date or months specified; required monthly saving set to 0.00."
            )

        entries.append(
            {
                "prio": prio,
                "required": _round_money(required_monthly),
            }
        )

    # Sort deterministically: highest priority score, earliest deadline, largest remaining, name
    entries.sort(
        key=lambda e: (
            -e["prio"]["priority_score"],
            e["prio"]["months_remaining"] if e["prio"]["months_remaining"] is not None else 999999,
            -e["prio"]["remaining_amount"],
            e["prio"]["name"],
        )
    )

    total_required = _round_money(sum((e["required"] for e in entries), Decimal("0.00")))
    allocations: List[GoalAllocationItem] = []

    if strategy == "priority":
        pool = available_d
        for e in entries:
            prio = e["prio"]
            req = e["required"]
            if prio["remaining_amount"] == 0:
                alloc = Decimal("0.00")
                shortfall = Decimal("0.00")
                status: Literal[
                    "completed", "fully_funded", "partially_funded", "unfunded", "overdue"
                ] = "completed"
                fully_funded = True
            else:
                alloc = _round_money(min(req, pool))
                pool = _round_money(pool - alloc)
                shortfall = _round_money(req - alloc)
                fully_funded = shortfall == 0
                if prio["is_overdue"]:
                    status = "overdue"
                elif fully_funded:
                    status = "fully_funded"
                elif alloc > 0:
                    status = "partially_funded"
                else:
                    status = "unfunded"

            allocations.append(
                GoalAllocationItem(
                    goal_id=prio["goal_id"],
                    name=prio["name"],
                    priority_level=prio["priority_level"],
                    priority_score=prio["priority_score"],
                    required_monthly_saving=req,
                    allocated_monthly_saving=alloc,
                    monthly_shortfall=shortfall,
                    fully_funded=fully_funded,
                    status=status,
                )
            )
    else:
        # Proportional strategy — round down so sum(allocated) <= available_d strictly
        for e in entries:
            prio = e["prio"]
            req = e["required"]
            if prio["remaining_amount"] == 0:
                alloc = Decimal("0.00")
                shortfall = Decimal("0.00")
                status = "completed"
                fully_funded = True
            elif total_required == 0:
                alloc = Decimal("0.00")
                shortfall = Decimal("0.00")
                status = "fully_funded"
                fully_funded = True
            elif total_required <= available_d:
                alloc = req
                shortfall = Decimal("0.00")
                status = "overdue" if prio["is_overdue"] else "fully_funded"
                fully_funded = True
            else:
                raw_share = (available_d * req) / total_required
                alloc = raw_share.quantize(Decimal("0.01"), rounding=ROUND_DOWN)
                shortfall = _round_money(req - alloc)
                fully_funded = shortfall == 0
                if prio["is_overdue"]:
                    status = "overdue"
                elif fully_funded:
                    status = "fully_funded"
                elif alloc > 0:
                    status = "partially_funded"
                else:
                    status = "unfunded"

            allocations.append(
                GoalAllocationItem(
                    goal_id=prio["goal_id"],
                    name=prio["name"],
                    priority_level=prio["priority_level"],
                    priority_score=prio["priority_score"],
                    required_monthly_saving=req,
                    allocated_monthly_saving=alloc,
                    monthly_shortfall=shortfall,
                    fully_funded=fully_funded,
                    status=status,
                )
            )

    total_allocated = _round_money(
        sum((a["allocated_monthly_saving"] for a in allocations), Decimal("0.00"))
    )
    unallocated = _round_money(available_d - total_allocated)
    total_shortfall = _round_money(
        sum((a["monthly_shortfall"] for a in allocations), Decimal("0.00"))
    )
    feasible = total_shortfall == 0 and not has_overdue

    if total_shortfall > 0:
        warnings.append(
            f"Total required monthly savings ({total_required}) exceeds available "
            f"savings ({available_d}) by {total_shortfall}."
        )

    return GoalDistributionResult(
        available_monthly_savings=available_d,
        total_required_monthly=total_required,
        total_allocated_monthly=total_allocated,
        unallocated_monthly_savings=unallocated,
        total_monthly_shortfall=total_shortfall,
        feasible=feasible,
        allocation_strategy=strategy,
        allocations=allocations,
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# Step 4: Predefined Financial Goal Templates
# ---------------------------------------------------------------------------

def _require_non_empty_text(value: str, field_name: str) -> str:
    """Validate that a required text field is a non-empty string."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value.strip()


def _build_goal_plan_result(
    template_id: str,
    name: str,
    target_amount: Decimal,
    current_savings: Decimal,
    target_date: Optional[DateInput],
    cost_breakdown: Dict[str, Decimal],
    assumptions: Dict[str, Any],
    available_monthly_savings: Optional[Numeric] = None,
    as_of_date: Optional[DateInput] = None,
    extra_warnings: Optional[List[str]] = None,
) -> GoalTemplatePlan:
    """Shared builder for template and custom goal plans."""
    target_d = _round_money(_require_non_negative(target_amount, "target_amount"))
    current_d = _round_money(_require_non_negative(current_savings, "current_savings"))
    remaining = calculate_goal_remaining(target_d, current_d)
    progress = (
        calculate_goal_progress(current_d, target_d)
        if target_d > 0
        else Decimal("100.0000")
    )

    warnings: List[str] = list(extra_warnings or [])
    target_date_str: Optional[str] = None
    required_monthly: Optional[Decimal] = None
    feasibility: Optional[GoalFeasibilityResult] = None

    as_of_dt = (
        _parse_iso_date(as_of_date, "as_of_date")
        if as_of_date is not None
        else date.today()
    )

    if target_date is not None:
        target_dt = _parse_iso_date(target_date, "target_date")
        target_date_str = target_dt.isoformat()
        if remaining == 0:
            required_monthly = Decimal("0.00")
        elif target_dt < as_of_dt:
            warnings.append(
                f"Target date ({target_date_str}) is in the past relative to {as_of_dt.isoformat()}."
            )
        else:
            required_monthly = calculate_required_monthly_saving(
                target_amount=target_d,
                current_amount=current_d,
                target_date=target_dt,
                as_of_date=as_of_dt,
            )

    if available_monthly_savings is not None:
        feasibility = evaluate_goal_feasibility(
            target_amount=target_d,
            current_amount=current_d,
            available_monthly_savings=available_monthly_savings,
            target_date=target_date_str,
            as_of_date=as_of_dt,
        )
        warnings.extend(feasibility["warnings"])
    else:
        warnings.append(
            "Feasibility not evaluated because available_monthly_savings was not provided."
        )

    return GoalTemplatePlan(
        template_id=template_id,
        name=name,
        target_amount=target_d,
        current_savings=current_d,
        remaining_amount=remaining,
        progress_pct=progress,
        target_date=target_date_str,
        required_monthly_saving=required_monthly,
        feasibility=feasibility,
        cost_breakdown=cost_breakdown,
        assumptions=assumptions,
        warnings=warnings,
    )


def build_vehicle_purchase_goal(
    vehicle_name: str,
    estimated_price: Numeric,
    current_savings: Numeric = Decimal("0"),
    target_date: Optional[DateInput] = None,
    purchase_method: Literal["cash", "financing"] = "cash",
    down_payment_pct: Optional[Numeric] = None,
    insurance_cost: Numeric = Decimal("0"),
    registration_cost: Numeric = Decimal("0"),
    accessory_cost: Numeric = Decimal("0"),
    available_monthly_savings: Optional[Numeric] = None,
    as_of_date: Optional[DateInput] = None,
) -> GoalTemplatePlan:
    """Build a configurable vehicle purchase goal (bike, scooter, car, etc.).

    - For 'cash', the required savings target is the full on-road cost.
    - For 'financing', the required savings target is the upfront amount
      (down payment + insurance + registration + accessories). EMI calculations
      are intentionally excluded and belong to Purchase Engine.
    """
    name = _require_non_empty_text(vehicle_name, "vehicle_name")
    price_d = _require_positive(_to_decimal(estimated_price, "estimated_price"), "estimated_price")
    current_d = _require_non_negative(_to_decimal(current_savings, "current_savings"), "current_savings")
    insurance_d = _require_non_negative(_to_decimal(insurance_cost, "insurance_cost"), "insurance_cost")
    registration_d = _require_non_negative(_to_decimal(registration_cost, "registration_cost"), "registration_cost")
    accessory_d = _require_non_negative(_to_decimal(accessory_cost, "accessory_cost"), "accessory_cost")

    method = str(purchase_method).strip().lower()
    if method not in ("cash", "financing"):
        raise ValueError(
            f"purchase_method must be 'cash' or 'financing', got {purchase_method!r}"
        )

    extra_warnings: List[str] = []
    assumptions: Dict[str, Any] = {"purchase_method": method}

    if method == "cash":
        if down_payment_pct is not None:
            extra_warnings.append(
                "down_payment_pct is ignored when purchase_method is 'cash'."
            )
        target_amount = add_money(price_d, insurance_d, registration_d, accessory_d)
        cost_breakdown: Dict[str, Decimal] = {
            "vehicle_price": _round_money(price_d),
            "insurance_cost": _round_money(insurance_d),
            "registration_cost": _round_money(registration_d),
            "accessory_cost": _round_money(accessory_d),
            "total_required": target_amount,
        }
    else:
        if down_payment_pct is None:
            raise ValueError(
                "down_payment_pct is required when purchase_method is 'financing'."
            )
        dp_pct_d = _require_non_negative(
            _to_decimal(down_payment_pct, "down_payment_pct"), "down_payment_pct"
        )
        if dp_pct_d > Decimal("100"):
            raise ValueError("down_payment_pct must be between 0 and 100")

        down_payment = _round_money((price_d * dp_pct_d) / Decimal("100"))
        financed_principal = _round_money(price_d - down_payment)
        target_amount = add_money(down_payment, insurance_d, registration_d, accessory_d)
        cost_breakdown = {
            "vehicle_price": _round_money(price_d),
            "down_payment": down_payment,
            "insurance_cost": _round_money(insurance_d),
            "registration_cost": _round_money(registration_d),
            "accessory_cost": _round_money(accessory_d),
            "total_required": target_amount,
            "financed_principal": financed_principal,
        }
        assumptions["down_payment_pct"] = str(dp_pct_d)
        assumptions["emi_note"] = (
            "EMI calculations are excluded from Goal Engine and belong to Purchase Engine."
        )

    return _build_goal_plan_result(
        template_id="vehicle_purchase",
        name=name,
        target_amount=target_amount,
        current_savings=current_d,
        target_date=target_date,
        cost_breakdown=cost_breakdown,
        assumptions=assumptions,
        available_monthly_savings=available_monthly_savings,
        as_of_date=as_of_date,
        extra_warnings=extra_warnings,
    )


def build_gadget_purchase_goal(
    product_name: str,
    estimated_price: Numeric,
    current_savings: Numeric = Decimal("0"),
    target_date: Optional[DateInput] = None,
    accessories_cost: Numeric = Decimal("0"),
    additional_costs: Numeric = Decimal("0"),
    available_monthly_savings: Optional[Numeric] = None,
    as_of_date: Optional[DateInput] = None,
) -> GoalTemplatePlan:
    """Build a configurable gadget purchase goal (laptop, phone, PC, camera)."""
    name = _require_non_empty_text(product_name, "product_name")
    price_d = _require_positive(_to_decimal(estimated_price, "estimated_price"), "estimated_price")
    current_d = _require_non_negative(_to_decimal(current_savings, "current_savings"), "current_savings")
    accessories_d = _require_non_negative(_to_decimal(accessories_cost, "accessories_cost"), "accessories_cost")
    additional_d = _require_non_negative(_to_decimal(additional_costs, "additional_costs"), "additional_costs")

    target_amount = add_money(price_d, accessories_d, additional_d)
    cost_breakdown: Dict[str, Decimal] = {
        "product_price": _round_money(price_d),
        "accessories_cost": _round_money(accessories_d),
        "additional_costs": _round_money(additional_d),
        "total_required": target_amount,
    }

    return _build_goal_plan_result(
        template_id="gadget_purchase",
        name=name,
        target_amount=target_amount,
        current_savings=current_d,
        target_date=target_date,
        cost_breakdown=cost_breakdown,
        assumptions={},
        available_monthly_savings=available_monthly_savings,
        as_of_date=as_of_date,
    )


def build_emergency_fund_goal(
    monthly_essential_expenses: Numeric,
    coverage_months: int,
    current_savings: Numeric = Decimal("0"),
    target_date: Optional[DateInput] = None,
    name: str = "Emergency Fund",
    available_monthly_savings: Optional[Numeric] = None,
    as_of_date: Optional[DateInput] = None,
) -> GoalTemplatePlan:
    """Build a configurable emergency fund goal.

    The user explicitly chooses `coverage_months`; no fixed number of months
    is forced.
    """
    goal_name = _require_non_empty_text(name, "name")
    monthly_d = _require_positive(
        _to_decimal(monthly_essential_expenses, "monthly_essential_expenses"),
        "monthly_essential_expenses",
    )
    if (
        isinstance(coverage_months, bool)
        or not isinstance(coverage_months, int)
        or coverage_months <= 0
    ):
        raise ValueError("coverage_months must be a positive integer")
    current_d = _require_non_negative(_to_decimal(current_savings, "current_savings"), "current_savings")

    target_amount = _round_money(monthly_d * Decimal(coverage_months))
    cost_breakdown: Dict[str, Decimal] = {
        "monthly_essential_expenses": _round_money(monthly_d),
        "total_required": target_amount,
    }
    assumptions: Dict[str, Any] = {
        "coverage_months": coverage_months,
    }

    return _build_goal_plan_result(
        template_id="emergency_fund",
        name=goal_name,
        target_amount=target_amount,
        current_savings=current_d,
        target_date=target_date,
        cost_breakdown=cost_breakdown,
        assumptions=assumptions,
        available_monthly_savings=available_monthly_savings,
        as_of_date=as_of_date,
    )


def build_travel_experience_goal(
    experience_name: str,
    estimated_total_cost: Numeric,
    current_savings: Numeric = Decimal("0"),
    target_date: Optional[DateInput] = None,
    additional_expenses: Numeric = Decimal("0"),
    available_monthly_savings: Optional[Numeric] = None,
    as_of_date: Optional[DateInput] = None,
) -> GoalTemplatePlan:
    """Build a configurable travel or experience goal."""
    name = _require_non_empty_text(experience_name, "experience_name")
    base_cost_d = _require_positive(
        _to_decimal(estimated_total_cost, "estimated_total_cost"),
        "estimated_total_cost",
    )
    current_d = _require_non_negative(_to_decimal(current_savings, "current_savings"), "current_savings")
    additional_d = _require_non_negative(
        _to_decimal(additional_expenses, "additional_expenses"), "additional_expenses"
    )

    target_amount = add_money(base_cost_d, additional_d)
    cost_breakdown: Dict[str, Decimal] = {
        "estimated_total_cost": _round_money(base_cost_d),
        "additional_expenses": _round_money(additional_d),
        "total_required": target_amount,
    }

    return _build_goal_plan_result(
        template_id="travel_experience",
        name=name,
        target_amount=target_amount,
        current_savings=current_d,
        target_date=target_date,
        cost_breakdown=cost_breakdown,
        assumptions={},
        available_monthly_savings=available_monthly_savings,
        as_of_date=as_of_date,
    )


# ---------------------------------------------------------------------------
# Step 5: Goal Template and Custom Goal APIs
# ---------------------------------------------------------------------------

def get_goal_templates() -> List[GoalTemplateDefinition]:
    """Return metadata definitions for all available financial goal templates."""
    return [
        GoalTemplateDefinition(
            template_id=defn["template_id"],
            title=defn["title"],
            description=defn["description"],
            required_fields=list(defn["required_fields"]),
            optional_fields=list(defn["optional_fields"]),
        )
        for defn in GOAL_TEMPLATE_DEFINITIONS.values()
    ]


def generate_goal_from_template(
    template_id: str,
    params: Dict[str, Any],
) -> GoalTemplatePlan:
    """Generate a structured goal plan from a predefined template ID.

    Validates template_id, required keys, and rejects unknown fields before
    delegating directly to the corresponding Step 4 template builder.
    """
    tid = _require_non_empty_text(template_id, "template_id").lower()
    if tid not in GOAL_TEMPLATE_DEFINITIONS:
        raise ValueError(
            f"Unknown template_id '{template_id}'. "
            f"Valid templates: {sorted(GOAL_TEMPLATE_DEFINITIONS)}"
        )
    if not isinstance(params, dict):
        raise TypeError("params must be a dict")

    definition = GOAL_TEMPLATE_DEFINITIONS[tid]
    missing = [f for f in definition["required_fields"] if f not in params]
    if missing:
        raise ValueError(
            f"Missing required field(s) for template '{tid}': {missing}"
        )

    allowed = set(definition["required_fields"]) | set(definition["optional_fields"])
    unknown = sorted(set(params.keys()) - allowed)
    if unknown:
        raise ValueError(
            f"Unknown field(s) for template '{tid}': {unknown}"
        )

    builders = {
        "vehicle_purchase": build_vehicle_purchase_goal,
        "gadget_purchase": build_gadget_purchase_goal,
        "emergency_fund": build_emergency_fund_goal,
        "travel_experience": build_travel_experience_goal,
    }
    return builders[tid](**params)


def generate_custom_goal_plan(
    name: str,
    target_amount: Numeric,
    current_savings: Numeric = Decimal("0"),
    target_date: Optional[DateInput] = None,
    available_monthly_savings: Optional[Numeric] = None,
    additional_costs: Numeric = Decimal("0"),
    as_of_date: Optional[DateInput] = None,
    notes: Optional[str] = None,
) -> GoalTemplatePlan:
    """Generate a structured goal plan for any user-defined custom goal.

    Reuses `_build_goal_plan_result` so calculations stay centralized.
    """
    goal_name = _require_non_empty_text(name, "name")
    base_d = _require_positive(_to_decimal(target_amount, "target_amount"), "target_amount")
    current_d = _require_non_negative(
        _to_decimal(current_savings, "current_savings"), "current_savings"
    )
    extra_d = _require_non_negative(
        _to_decimal(additional_costs, "additional_costs"), "additional_costs"
    )

    total_target = add_money(base_d, extra_d)
    cost_breakdown: Dict[str, Decimal] = {
        "base_target_amount": _round_money(base_d),
        "additional_costs": _round_money(extra_d),
        "total_required": total_target,
    }
    assumptions: Dict[str, Any] = {}
    if notes is not None and str(notes).strip():
        assumptions["notes"] = str(notes).strip()

    return _build_goal_plan_result(
        template_id="custom",
        name=goal_name,
        target_amount=total_target,
        current_savings=current_d,
        target_date=target_date,
        cost_breakdown=cost_breakdown,
        assumptions=assumptions,
        available_monthly_savings=available_monthly_savings,
        as_of_date=as_of_date,
    )


# ---------------------------------------------------------------------------
# Step 6: Goal Alerts and Summaries
# ---------------------------------------------------------------------------

def _now_iso() -> str:
    """Return current UTC timestamp as ISO-8601 string."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def generate_goal_alerts(
    goal: Dict[str, Any],
    available_monthly_savings: Optional[Numeric] = None,
    previous_required_monthly: Optional[Numeric] = None,
    expected_progress_pct: Optional[Numeric] = None,
    as_of_date: Optional[DateInput] = None,
    approaching_days: int = 30,
    currency: str = "INR",
) -> List[GoalAlert]:
    """Generate structured alerts for a single financial goal.

    Covers completion, overdue/approaching deadlines, infeasibility, falling
    behind schedule, and increases in required monthly savings.
    """
    if not isinstance(goal, dict):
        raise TypeError("goal must be a dict")
    if isinstance(approaching_days, bool) or approaching_days < 0:
        raise ValueError("approaching_days must be a non-negative integer")

    goal_id_raw = goal.get("goal_id") or goal.get("id")
    goal_id = str(goal_id_raw) if goal_id_raw is not None else None
    goal_name = _require_non_empty_text(str(goal.get("name", "Unnamed Goal")), "name")

    target_d = _require_positive(
        _to_decimal(goal.get("target_amount", "0"), "target_amount"), "target_amount"
    )
    current_raw = goal.get("current_savings", goal.get("current_amount", "0"))
    current_d = _require_non_negative(
        _to_decimal(current_raw, "current_savings"), "current_savings"
    )
    remaining = calculate_goal_remaining(target_d, current_d)
    progress_pct = calculate_goal_progress(current_d, target_d)

    as_of_dt = (
        _parse_iso_date(as_of_date, "as_of_date")
        if as_of_date is not None
        else date.today()
    )

    alerts: List[GoalAlert] = []
    seen: set = set()

    def _add(
        alert_type: Literal[
            "goal_completed",
            "deadline_passed",
            "deadline_approaching",
            "goal_infeasible",
            "behind_schedule",
            "required_saving_increased",
        ],
        severity: Literal["info", "warning", "critical"],
        message: str,
        amount: Optional[Decimal] = None,
        threshold: Optional[Decimal] = None,
    ) -> None:
        key = (alert_type, goal_name)
        if key in seen:
            return
        seen.add(key)
        alerts.append(
            GoalAlert(
                alert_id=f"goal-alert-{len(alerts) + 1:03d}",
                alert_type=alert_type,
                severity=severity,
                goal_id=goal_id,
                goal_name=goal_name,
                message=message,
                amount=amount,
                threshold=threshold,
                created_at=_now_iso(),
            )
        )

    if remaining == 0:
        _add(
            alert_type="goal_completed",
            severity="info",
            message=f"Goal '{goal_name}' is completed ({currency} {_round_money(current_d)} of {currency} {_round_money(target_d)}).",
            amount=_round_money(current_d),
            threshold=_round_money(target_d),
        )
        return alerts

    target_date_val = goal.get("target_date")
    months_val = goal.get("months")
    required_monthly: Optional[Decimal] = None
    is_overdue = False

    if target_date_val is not None:
        target_dt = _parse_iso_date(target_date_val, "target_date")
        days_left = (target_dt - as_of_dt).days
        if days_left < 0:
            is_overdue = True
            _add(
                alert_type="deadline_passed",
                severity="critical",
                message=(
                    f"Goal '{goal_name}' deadline ({target_dt.isoformat()}) has passed "
                    f"with {currency} {remaining} remaining."
                ),
                amount=remaining,
                threshold=Decimal("0.00"),
            )
        else:
            if days_left <= approaching_days:
                _add(
                    alert_type="deadline_approaching",
                    severity="warning",
                    message=(
                        f"Goal '{goal_name}' deadline ({target_dt.isoformat()}) is in "
                        f"{days_left} day(s) with {currency} {remaining} remaining."
                    ),
                    amount=remaining,
                    threshold=Decimal(approaching_days),
                )
            required_monthly = calculate_required_monthly_saving(
                target_amount=target_d,
                current_amount=current_d,
                target_date=target_dt,
                as_of_date=as_of_dt,
            )
    elif months_val is not None:
        required_monthly = calculate_required_monthly_saving(
            target_amount=target_d,
            current_amount=current_d,
            months=months_val,
        )

    if available_monthly_savings is not None and not is_overdue:
        feasibility = evaluate_goal_feasibility(
            target_amount=target_d,
            current_amount=current_d,
            available_monthly_savings=available_monthly_savings,
            target_date=target_date_val,
            months=None if target_date_val is not None else months_val,
            as_of_date=as_of_dt,
        )
        if not feasibility["feasible"]:
            _add(
                alert_type="goal_infeasible",
                severity="critical",
                message=(
                    f"Goal '{goal_name}' is not feasible with {currency} "
                    f"{feasibility['available_monthly_savings']}/month available."
                ),
                amount=feasibility["monthly_gap"],
                threshold=feasibility["required_monthly_saving"],
            )

    if expected_progress_pct is not None:
        expected_d = _require_non_negative(
            _to_decimal(expected_progress_pct, "expected_progress_pct"),
            "expected_progress_pct",
        )
        if progress_pct < expected_d:
            _add(
                alert_type="behind_schedule",
                severity="warning",
                message=(
                    f"Goal '{goal_name}' is behind schedule: {progress_pct}% complete "
                    f"vs expected {expected_d}%."
                ),
                amount=progress_pct,
                threshold=_round_money(expected_d, decimal_places=4),
            )

    if previous_required_monthly is not None and required_monthly is not None:
        prev_req_d = _round_money(
            _require_non_negative(
                _to_decimal(previous_required_monthly, "previous_required_monthly"),
                "previous_required_monthly",
            )
        )
        if required_monthly > prev_req_d:
            _add(
                alert_type="required_saving_increased",
                severity="warning",
                message=(
                    f"Required monthly saving for '{goal_name}' increased from "
                    f"{currency} {prev_req_d} to {currency} {required_monthly}."
                ),
                amount=required_monthly,
                threshold=prev_req_d,
            )

    severity_order = {"critical": 0, "warning": 1, "info": 2}
    alerts.sort(key=lambda a: severity_order.get(a["severity"], 99))
    return alerts


def generate_goal_summary(
    goal: Dict[str, Any],
    available_monthly_savings: Optional[Numeric] = None,
    previous_required_monthly: Optional[Numeric] = None,
    expected_progress_pct: Optional[Numeric] = None,
    as_of_date: Optional[DateInput] = None,
    approaching_days: int = 30,
    currency: str = "INR",
) -> GoalSummary:
    """Generate a structured summary of a financial goal for agents and UI."""
    if not isinstance(goal, dict):
        raise TypeError("goal must be a dict")

    goal_id_raw = goal.get("goal_id") or goal.get("id")
    goal_id = str(goal_id_raw) if goal_id_raw is not None else None
    goal_name = _require_non_empty_text(str(goal.get("name", "Unnamed Goal")), "name")

    target_d = _round_money(
        _require_positive(
            _to_decimal(goal.get("target_amount", "0"), "target_amount"), "target_amount"
        )
    )
    current_raw = goal.get("current_savings", goal.get("current_amount", "0"))
    current_d = _round_money(
        _require_non_negative(
            _to_decimal(current_raw, "current_savings"), "current_savings"
        )
    )
    remaining = calculate_goal_remaining(target_d, current_d)
    completion_pct = calculate_goal_progress(current_d, target_d)
    is_completed = remaining == 0

    as_of_dt = (
        _parse_iso_date(as_of_date, "as_of_date")
        if as_of_date is not None
        else date.today()
    )

    target_date_val = goal.get("target_date")
    months_val = goal.get("months")
    target_date_str: Optional[str] = None
    required_monthly: Optional[Decimal] = None
    warnings: List[str] = []

    if target_date_val is not None:
        target_dt = _parse_iso_date(target_date_val, "target_date")
        target_date_str = target_dt.isoformat()
        if is_completed:
            required_monthly = Decimal("0.00")
        elif target_dt >= as_of_dt:
            required_monthly = calculate_required_monthly_saving(
                target_amount=target_d,
                current_amount=current_d,
                target_date=target_dt,
                as_of_date=as_of_dt,
            )
    elif months_val is not None:
        required_monthly = (
            Decimal("0.00")
            if is_completed
            else calculate_required_monthly_saving(
                target_amount=target_d,
                current_amount=current_d,
                months=months_val,
            )
        )

    if is_completed:
        feasibility_status: Literal[
            "completed", "feasible", "tight", "infeasible", "overdue", "unknown"
        ] = "completed"
    elif available_monthly_savings is not None:
        feasibility = evaluate_goal_feasibility(
            target_amount=target_d,
            current_amount=current_d,
            available_monthly_savings=available_monthly_savings,
            target_date=target_date_str,
            months=None if target_date_str is not None else months_val,
            as_of_date=as_of_dt,
        )
        feasibility_status = feasibility["status"]
        warnings.extend(feasibility["warnings"])
    elif target_date_str is not None and _parse_iso_date(target_date_str) < as_of_dt:
        feasibility_status = "overdue"
        warnings.append(f"Goal deadline ({target_date_str}) has already passed.")
    else:
        feasibility_status = "unknown"

    alerts = generate_goal_alerts(
        goal=goal,
        available_monthly_savings=available_monthly_savings,
        previous_required_monthly=previous_required_monthly,
        expected_progress_pct=expected_progress_pct,
        as_of_date=as_of_dt,
        approaching_days=approaching_days,
        currency=currency,
    )

    return GoalSummary(
        goal_id=goal_id,
        name=goal_name,
        target_amount=target_d,
        current_savings=current_d,
        remaining_amount=remaining,
        completion_percentage=completion_pct,
        target_date=target_date_str,
        required_monthly_saving=required_monthly,
        feasibility_status=feasibility_status,
        is_completed=is_completed,
        alerts=alerts,
        warnings=warnings,
    )
