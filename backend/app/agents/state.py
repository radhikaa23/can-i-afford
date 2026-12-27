"""
Shared LangGraph state for TaskPilot Finance AI.

Defines FinanceState, the single TypedDict shared by all agent nodes in the
Finance StateGraph. Contains no business logic, no API keys, no database
connections, and no SDK clients.

Design decisions:
- Monetary values are stored as Decimal-compatible strings (never float).
  Rounding and currency math live in app/finance/* engines, never here.
- Timestamps are ISO-8601 strings so the state stays JSON-serializable for
  LangGraph checkpointers (MemorySaver, PostgresSaver, ...).
- Only `messages` uses a reducer (`add_messages`). Every other field is
  replaced wholesale when a node returns an update for it.
- Required fields: user_id, conversation_id, messages (needed at graph creation).
- All other fields use NotRequired — they are populated as the workflow runs.
- Nested sub-types use total=False for partial updates from DB queries.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, NotRequired, Optional, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


# ---------------------------------------------------------------------------
# Vocabularies
# ---------------------------------------------------------------------------

AgentName = Literal["coordinator", "purchase_advisor", "goal_planner", "spending_watch"]

Intent = Literal["budget", "goal", "purchase", "spending", "general"]

WorkflowStatus = Literal[
    "running",
    "waiting_for_clarification",
    "waiting_for_approval",
    "completed",
    "failed",
]

ApprovalStatus = Literal["pending", "approved", "rejected", "expired"]

TransactionType = Literal["income", "expense"]

GoalStatus = Literal["active", "completed", "paused"]

BudgetPeriod = Literal["monthly", "weekly"]

ActionType = Literal[
    "add_expense",
    "update_expense",
    "create_goal",
    "update_goal",
    "update_budget",
    "generate_purchase_plan",
]

AlertSeverity = Literal["info", "warning", "critical"]


# ---------------------------------------------------------------------------
# Financial sub-types (data only; engines own calculations)
# ---------------------------------------------------------------------------

class Profile(TypedDict, total=False):
    """User financial profile from the profiles table."""
    id: str
    user_id: str
    name: str
    monthly_income: str       # Decimal-compatible string
    currency: str
    created_at: str           # ISO-8601


class Budget(TypedDict, total=False):
    """Category-wise budget allocation from the budgets table."""
    id: str
    user_id: str
    category: str
    budget_amount: str        # Decimal-compatible string
    period: BudgetPeriod
    start_date: str           # ISO-8601
    end_date: NotRequired[Optional[str]]
    created_at: str           # ISO-8601


class BudgetSummary(TypedDict, total=False):
    """Aggregated budget snapshot."""
    total_budgeted: str       # Decimal-compatible string
    total_spent: str          # Decimal-compatible string
    remaining: str            # Decimal-compatible string
    currency: str
    period: str
    updated_at: str           # ISO-8601


class Expense(TypedDict, total=False):
    """Individual transaction from the expenses table."""
    id: str
    user_id: str
    transaction_type: TransactionType
    amount: str               # Decimal-compatible string
    category: str
    description: str
    transaction_date: str     # ISO-8601
    created_at: str           # ISO-8601


class Goal(TypedDict, total=False):
    """Savings goal from the goals table."""
    id: str
    user_id: str
    title: str
    target_amount: str        # Decimal-compatible string
    current_amount: str       # Decimal-compatible string
    deadline: str             # ISO-8601
    status: GoalStatus
    created_at: str           # ISO-8601


class SpendingAnalysis(TypedDict, total=False):
    """Aggregated spending analysis."""
    period: str
    total_spent: str          # Decimal-compatible string
    currency: str
    category_breakdown: dict[str, str]
    transaction_count: int
    last_updated: str         # ISO-8601


class PurchaseInfo(TypedDict, total=False):
    """Purchase under consideration by purchase_advisor."""
    item_name: str
    estimated_cost: str       # Decimal-compatible string
    currency: str
    category: str
    urgency: Literal["low", "medium", "high"]
    user_question: str
    considered_by: AgentName
    created_at: str           # ISO-8601


# ---------------------------------------------------------------------------
# Agent communication sub-types
# ---------------------------------------------------------------------------

class Proposal(TypedDict, total=False):
    """Proposed action awaiting or approved via the approval workflow."""
    proposal_id: str
    proposing_agent: AgentName
    target_agent: NotRequired[Optional[AgentName]]
    action_type: ActionType
    title: str
    description: str
    proposal_data: dict       # structured data mirroring approval_requests.proposal_data
    financial_impact: NotRequired[Optional[str]]
    currency: str
    recommended_action: str
    created_at: str           # ISO-8601
    expires_at: NotRequired[Optional[str]]


class Approval(TypedDict, total=False):
    """Human approval state, mirroring approval_requests table."""
    approval_id: str
    user_id: str
    conversation_id: NotRequired[Optional[str]]
    action_type: ActionType
    proposal_data: dict
    status: ApprovalStatus
    created_at: str           # ISO-8601
    resolved_at: NotRequired[Optional[str]]


class Alert(TypedDict, total=False):
    alert_id: str
    agent: AgentName
    severity: AlertSeverity
    message: str
    created_at: str           # ISO-8601
    acknowledged: bool


class ToolResult(TypedDict, total=False):
    tool_name: str
    success: bool
    result: Optional[str]
    error: Optional[str]
    executed_at: str          # ISO-8601


# ---------------------------------------------------------------------------
# Data collection / clarification sub-type
# ---------------------------------------------------------------------------

class ClarificationInfo(TypedDict, total=False):
    required_data: list[str]
    missing_data: list[str]
    pending_question: NotRequired[Optional[str]]


# ---------------------------------------------------------------------------
# Workflow error sub-type
# ---------------------------------------------------------------------------

class ErrorInfo(TypedDict, total=False):
    code: str
    message: str
    agent: NotRequired[Optional[AgentName]]
    occurred_at: str          # ISO-8601
    recoverable: bool


# ---------------------------------------------------------------------------
# Main state
# ---------------------------------------------------------------------------

class FinanceState(TypedDict):
    """
    Single shared state for the Finance StateGraph.

    Required fields (must be present at graph creation):
    - user_id, conversation_id, messages

    All other fields are NotRequired and populated as the workflow runs.
    Nested sub-types use total=False for partial updates from DB queries.
    """

    # --- A. Identity and conversation context ---
    user_id: str
    conversation_id: str
    messages: Annotated[list[AnyMessage], add_messages]

    # --- B. Financial context ---
    profile: NotRequired[Optional[Profile]]
    budget: NotRequired[Optional[BudgetSummary]]
    budgets: NotRequired[list[Budget]]
    expenses: NotRequired[list[Expense]]
    goals: NotRequired[list[Goal]]

    # --- C. Agent routing ---
    intent: NotRequired[Optional[Intent]]
    active_agent: NotRequired[Optional[AgentName]]
    next_action: NotRequired[Optional[str]]

    # --- D. Agent-specific analysis ---
    purchase: NotRequired[Optional[PurchaseInfo]]
    spending: NotRequired[Optional[SpendingAnalysis]]

    # --- E. Data collection and clarification ---
    required_data: NotRequired[list[str]]
    missing_data: NotRequired[list[str]]
    pending_question: NotRequired[Optional[str]]

    # --- F. Proposed actions and approvals ---
    proposal: NotRequired[Optional[Proposal]]
    approval: NotRequired[Optional[Approval]]

    # --- G. Shared agent information ---
    alerts: NotRequired[list[Alert]]
    tool_results: NotRequired[list[ToolResult]]

    # --- H. Backend handoff and dashboard events ---
    save_handoff: NotRequired[Optional[dict[str, Any]]]
    dashboard_updates: NotRequired[list[dict[str, Any]]]
    dashboard_events: NotRequired[list[dict[str, Any]]]

    # --- I. Workflow execution ---
    workflow_status: NotRequired[WorkflowStatus]
    final_response: NotRequired[Optional[str]]
    error: NotRequired[Optional[ErrorInfo]]
    updated_at: NotRequired[Optional[str]]
