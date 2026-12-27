"""
Spending Watch Agent for TaskPilot Finance AI.

Analyses expenses, spending trends, top categories, budget comparison, and
generates spending insights and alerts using existing spending, expense, and
budget tools. Writes structured results into FinanceState. For mutating
actions (add/update expense), emits a proposal and sets workflow_status to
"waiting_for_approval" — the agent never persists directly.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Callable, Optional, Literal

from langchain_core.messages import AnyMessage, HumanMessage, SystemMessage
from langchain_core.tools import StructuredTool
from langchain_core.runnables import Runnable
from pydantic import BaseModel, Field

from app.agents.state import (
    FinanceState,
    AgentName,
    ErrorInfo,
    Intent,
    Proposal,
    ActionType,
)
from app.integrations.sarvam.model_factory import get_chat_model


# ---------------------------------------------------------------------------
# Structured output schema
# ---------------------------------------------------------------------------

class SpendingWatchOutput(BaseModel):
    """Structured decision produced by the Spending Watch agent."""

    action_type: Literal[
        "analyze_spending",
        "top_categories",
        "spending_trends",
        "budget_comparison",
        "add_expense",
        "update_expense",
        "general",
    ] = Field(
        description="Type of spending analysis to perform."
    )
    period: Optional[str] = Field(
        default=None,
        description="Optional YYYY-MM calendar month for filtering."
    )
    period_start: Optional[str] = Field(
        default=None,
        description="Optional ISO-8601 start date for custom range."
    )
    period_end: Optional[str] = Field(
        default=None,
        description="Optional ISO-8601 end date for custom range."
    )
    previous_period: Optional[str] = Field(
        default=None,
        description="Optional previous YYYY-MM month for trend comparison."
    )
    previous_period_start: Optional[str] = Field(
        default=None,
        description="Optional previous period start date."
    )
    previous_period_end: Optional[str] = Field(
        default=None,
        description="Optional previous period end date."
    )
    category: Optional[str] = Field(
        default=None,
        description="Expense category to filter by (for category-specific queries)."
    )
    amount: Optional[str] = Field(
        default=None,
        description="Transaction amount as a Decimal-compatible string (for add_expense)."
    )
    description: Optional[str] = Field(
        default=None,
        description="Transaction description (for add_expense/update_expense)."
    )
    expense_id: Optional[str] = Field(
        default=None,
        description="ID of the existing expense to update (required for update_expense)."
    )
    transaction_type: Literal["income", "expense"] = Field(
        default="expense",
        description="Transaction type: 'income' or 'expense'."
    )
    include_budgets: bool = Field(
        default=True,
        description="Include budget comparison in spending summary."
    )
    needs_clarification: bool = Field(
        default=False,
        description="Whether the user request is missing required information."
    )
    clarification_question: Optional[str] = Field(
        default=None,
        description="Question to ask the user when clarification is needed."
    )
    reasoning: str = Field(
        description="Short explanation of the decision."
    )


# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------

SPENDING_WATCH_SYSTEM_PROMPT = """\
You are the Spending Watch agent for TaskPilot Finance AI, a personal finance assistant.

Your job is to help users analyse expenses, identify spending trends, find top
spending categories, compare spending against budgets, and generate spending
insights and alerts.

## Available context
The system has already fetched the user's recent expenses and budget context.
A summary is provided below the user message. Use this to understand what data
is already available.

## Action types
- analyze_spending: Full spending summary with totals, categories, daily average,
  top categories, trends, insights, and alerts. Needs: optional period.
- top_categories: Top N spending categories ranked by amount. Needs: optional
  period, limit.
- spending_trends: Compare current-period spending against previous-period
  spending. Needs: current period and previous period.
- budget_comparison: Compare actual spending against allocated budgets with
  insights and alerts. Needs: optional period, include_budgets=true.
- add_expense: Propose adding a new expense or income transaction. Needs: amount,
  category, description, optional transaction_type and transaction_date.
- update_expense: Propose updating an existing expense. Needs: expense_id and at
  least one field to update.
- general: Greetings or questions that do not fit the above.

## Instructions
1. Read the user's latest message carefully.
2. Review the available expense and budget context.
3. Classify the action_type.
4. Extract period, category, amount, description, transaction_type,
   previous_period, include_budgets if mentioned or available.
5. For add_expense, amount, category, and description are required.
   If missing, set needs_clarification=true.
6. For spending_trends, both current and previous periods are needed.
   If previous period is missing, you can still proceed with current only.
7. Provide a brief reasoning.
8. Output ONLY structured data matching the schema. Do not add extra text.

## Monetary values
All monetary values must be strings (e.g. "5000.00"), never floats.
"""


# ---------------------------------------------------------------------------
# LLM structured-output helper (with JSON fallback)
# ---------------------------------------------------------------------------

def _get_structured_llm() -> Runnable:
    """Return a LangChain runnable that yields SpendingWatchOutput."""
    model = get_chat_model()
    return model.with_structured_output(SpendingWatchOutput)


def _invoke_structured(messages: list[AnyMessage]) -> SpendingWatchOutput:
    """Invoke the LLM and return a validated SpendingWatchOutput.

    Tries native structured output first; falls back to prompting for raw JSON
    and parsing with Pydantic if structured output is unsupported or fails.
    """
    model = get_chat_model()
    try:
        structured = model.with_structured_output(SpendingWatchOutput)
        result = structured.invoke(messages)
        if isinstance(result, SpendingWatchOutput):
            return result
        if isinstance(result, dict):
            return SpendingWatchOutput.model_validate(result)
        content = getattr(result, "content", str(result))
        return SpendingWatchOutput.model_validate_json(str(content))
    except Exception:
        json_messages = list(messages) + [
            HumanMessage(
                content="Respond with ONLY valid JSON matching the requested schema. No extra text."
            )
        ]
        result = model.invoke(json_messages)
        content = getattr(result, "content", str(result))
        return SpendingWatchOutput.model_validate_json(str(content))


# ---------------------------------------------------------------------------
# Bound-tool helpers
# ---------------------------------------------------------------------------

def _find_tool(tools: list[StructuredTool], name: str) -> Optional[StructuredTool]:
    """Find a bound StructuredTool by its registered name."""
    for tool in tools:
        if tool.name == name:
            return tool
    return None


def _call_tool(
    tools: list[StructuredTool],
    name: str,
    args: dict[str, Any],
) -> dict[str, Any]:
    """Call a bound StructuredTool and return its envelope dict."""
    tool = _find_tool(tools, name)
    if tool is None:
        return {
            "ok": False,
            "tool": name,
            "data": None,
            "error": f"Tool '{name}' not bound to spending watch node.",
        }
    try:
        return tool.invoke(args)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "tool": name, "data": None, "error": str(exc)}


def _extract_ok_data(envelope: dict[str, Any] | None) -> Any:
    """Extract the data payload from an ok_result envelope, or None on error."""
    if not envelope or not isinstance(envelope, dict):
        return None
    if not envelope.get("ok", False):
        return None
    return envelope.get("data")


def _build_context_summary(
    expenses: Optional[list[dict]],
    budgets: Optional[list[dict]],
) -> str:
    """Build a text summary of available financial context for the LLM."""
    lines: list[str] = []

    if expenses is not None:
        lines.append(f"- Expenses: {len(expenses)} transaction(s) (AVAILABLE)")
    else:
        lines.append("- Expenses: NOT AVAILABLE")

    if budgets is not None:
        lines.append(f"- Budgets: {len(budgets)} category budget(s) (AVAILABLE)")
    else:
        lines.append("- Budgets: NOT AVAILABLE")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Node factory
# ---------------------------------------------------------------------------

def create_spending_watch_node(spending_tools: list[StructuredTool]) -> Callable[[FinanceState], dict[str, Any]]:
    """Create a Spending Watch LangGraph node bound to user-scoped tools.

    The node:
    1. Fetches expense and budget context from bound tools.
    2. Invokes Sarvam to classify the spending-domain action and extract parameters.
    3. Calls the matching existing tool:
       - get_spending_summary (analyze_spending)
       - get_top_spending_categories (top_categories)
       - analyse_spending_trends (spending_trends)
       - get_spending_insights (budget_comparison)
       - add_expense / update_expense (mutating, requires approval)
    4. Writes results into FinanceState. For add/update expense, emits a
       proposal and sets workflow_status to "waiting_for_approval".

    Args:
        spending_tools: User-scoped spending tools from build_agent_tools("spending_watch", ...).

    Returns:
        A LangGraph node function (state: FinanceState) -> dict.
    """

    def spending_watch_node(state: FinanceState) -> dict[str, Any]:
        messages = state.get("messages", [])
        if not messages:
            return {
                "error": _error_info(
                    "NO_USER_MESSAGE",
                    "No user message found in state.",
                    recoverable=True,
                ),
                "workflow_status": "failed",
            }

        # Latest user message content for the LLM.
        user_messages = [m for m in messages if isinstance(m, HumanMessage)]
        latest_user_content = user_messages[-1].content if user_messages else ""

        # ------------------------------------------------------------------
        # STEP 1: Fetch expense and budget context from bound tools
        # ------------------------------------------------------------------
        expenses: Optional[list[dict]] = state.get("expenses")
        budgets: Optional[list[dict]] = state.get("budgets")

        # Try to fetch fresh expenses from bound expense tools
        recent_expenses_tool = _find_tool(spending_tools, "get_recent_expenses")

        if recent_expenses_tool is not None and expenses is None:
            envelope = _call_tool(spending_tools, "get_recent_expenses", {"limit": 50})
            data = _extract_ok_data(envelope)
            if isinstance(data, list):
                expenses = data

        context_summary = _build_context_summary(expenses, budgets)

        # ------------------------------------------------------------------
        # STEP 2: Invoke Sarvam to classify the spending-domain action
        # ------------------------------------------------------------------
        llm_messages: list[AnyMessage] = [
            SystemMessage(content=SPENDING_WATCH_SYSTEM_PROMPT),
            HumanMessage(
                content=(
                    f"User message: {latest_user_content}\n\n"
                    f"Available financial context:\n{context_summary}"
                )
            ),
        ] + messages

        try:
            decision = _invoke_structured(llm_messages)
        except Exception as exc:  # noqa: BLE001
            return {
                "error": _error_info(
                    "LLM_SPENDING_WATCH_FAILED",
                    str(exc),
                    recoverable=True,
                ),
                "workflow_status": "failed",
            }

        # ------------------------------------------------------------------
        # STEP 3: Build base state update
        # ------------------------------------------------------------------
        update: dict[str, Any] = {
            "intent": "spending",  # type: ignore[assignment]  # 'spending' is a valid Intent
            "active_agent": "spending_watch",  # type: ignore[assignment]  # valid AgentName
            "next_action": _next_action_for_decision(decision),
            "required_data": [],
            "missing_data": [],
            "updated_at": _now_iso(),
        }

        # Persist fetched expenses into state
        if expenses is not None:
            update["expenses"] = expenses
        if budgets is not None:
            update["budgets"] = budgets

        # ------------------------------------------------------------------
        # STEP 4: Clarification branch
        # ------------------------------------------------------------------
        if decision.needs_clarification:
            update["pending_question"] = (
                decision.clarification_question
                or "Could you provide more details about your spending query?"
            )
            update["workflow_status"] = "waiting_for_clarification"
            return update

        # ------------------------------------------------------------------
        # STEP 5: Dispatch to the appropriate existing spending/expense tool
        # ------------------------------------------------------------------
        action = decision.action_type
        tool_result: dict[str, Any] = {"ok": False, "data": None, "error": "unknown action"}

        if action == "analyze_spending":
            tool_result = _call_tool(spending_tools, "get_spending_summary", {
                "period": decision.period,
                "period_start": decision.period_start,
                "period_end": decision.period_end,
                "previous_period": decision.previous_period,
                "previous_period_start": decision.previous_period_start,
                "previous_period_end": decision.previous_period_end,
                "include_budgets": decision.include_budgets,
                "top_categories_limit": 5,
            })

        elif action == "top_categories":
            tool_result = _call_tool(spending_tools, "get_top_spending_categories", {
                "limit": 5,
                "period": decision.period,
                "period_start": decision.period_start,
                "period_end": decision.period_end,
            })

        elif action == "spending_trends":
            tool_result = _call_tool(spending_tools, "analyse_spending_trends", {
                "current_period": decision.period,
                "current_start": decision.period_start,
                "current_end": decision.period_end,
                "previous_period": decision.previous_period,
                "previous_start": decision.previous_period_start,
                "previous_end": decision.previous_period_end,
            })

        elif action == "budget_comparison":
            tool_result = _call_tool(spending_tools, "get_spending_insights", {
                "period": decision.period,
                "period_start": decision.period_start,
                "period_end": decision.period_end,
                "previous_period": decision.previous_period,
                "previous_period_start": decision.previous_period_start,
                "previous_period_end": decision.previous_period_end,
                "include_budgets": decision.include_budgets,
            })

        elif action == "add_expense":
            if decision.amount is None or decision.category is None or decision.description is None:
                tool_result = {
                    "ok": False,
                    "tool": "add_expense",
                    "data": None,
                    "error": "amount, category, and description are required to add an expense.",
                }
            else:
                tool_result = _call_tool(spending_tools, "add_expense", {
                    "amount": decision.amount,
                    "category": decision.category,
                    "description": decision.description,
                    "transaction_type": decision.transaction_type,
                    "transaction_date": decision.period_start,  # reuse period_start as date hint
                })

        elif action == "update_expense":
            if not decision.expense_id:
                tool_result = {
                    "ok": False,
                    "tool": "update_expense",
                    "data": None,
                    "error": "update_expense requires an expense_id which must be provided explicitly.",
                }
            else:
                tool_result = _call_tool(spending_tools, "update_expense", {
                    "expense_id": decision.expense_id,
                    "amount": decision.amount,
                    "category": decision.category,
                    "description": decision.description,
                    "transaction_type": decision.transaction_type,
                    "transaction_date": decision.period_start,
                })

        else:
            # general spending query
            tool_result = {
                "ok": True,
                "tool": "general_spending_response",
                "data": {
                    "message": "I can help you analyse spending, find top categories, "
                               "compare against budgets, or add expenses. What would you like to know?",
                },
                "error": None,
            }

        # ------------------------------------------------------------------
        # STEP 6: Merge tool result into state update
        # ------------------------------------------------------------------
        if tool_result.get("ok"):
            update["tool_results"] = [
                {
                    "tool_name": tool_result.get("tool", "spending_tool"),
                    "success": True,
                    "result": str(tool_result.get("data")),
                    "error": None,
                    "executed_at": _now_iso(),
                }
            ]

            # For add_expense, the tool returns requires_approval=True -> emit proposal
            if action == "add_expense":
                data = tool_result.get("data")
                requires_approval = tool_result.get("requires_approval", False)
                if isinstance(data, dict) and requires_approval:
                    proposal = _build_add_expense_proposal(decision, data)
                    if proposal is not None:
                        update["proposal"] = proposal
                        update["workflow_status"] = "waiting_for_approval"
                    else:
                        update["workflow_status"] = "running"
                else:
                    update["workflow_status"] = "running"
            elif action == "update_expense":
                data = tool_result.get("data")
                requires_approval = tool_result.get("requires_approval", False)
                if isinstance(data, dict) and requires_approval:
                    proposal = _build_update_expense_proposal(decision, data)
                    if proposal is not None:
                        update["proposal"] = proposal
                        update["workflow_status"] = "waiting_for_approval"
                    else:
                        update["workflow_status"] = "running"
                else:
                    update["workflow_status"] = "running"
            else:
                # For analysis actions, extract spending analysis into state
                if action == "analyze_spending":
                    data = tool_result.get("data")
                    if isinstance(data, dict):
                        spending_analysis: dict[str, Any] = {}
                        if data.get("period"):
                            spending_analysis["period"] = data["period"]
                        if data.get("total_spending") is not None:
                            spending_analysis["total_spent"] = str(data["total_spending"])
                        if data.get("category_spending") is not None:
                            spending_analysis["category_breakdown"] = {
                                k: str(v) for k, v in data["category_spending"].items()
                            }
                        if data.get("average_daily_spending") is not None:
                            spending_analysis["average_daily"] = str(data["average_daily_spending"])
                        spending_analysis["transaction_count"] = len(expenses or [])
                        spending_analysis["last_updated"] = _now_iso()
                        update["spending"] = spending_analysis

                        # Extract alerts from insights if present
                        insights = data.get("insights", [])
                        if isinstance(insights, list):
                            alert_list: list[dict[str, Any]] = []
                            for i, insight in enumerate(insights):
                                if isinstance(insight, dict):
                                    alert_list.append({
                                        "alert_id": f"spend-{i+1:03d}",
                                        "agent": "spending_watch",
                                        "severity": insight.get("severity", "info"),
                                        "message": insight.get("message", ""),
                                        "created_at": _now_iso(),
                                        "acknowledged": False,
                                    })
                            if alert_list:
                                update["alerts"] = alert_list

                update["workflow_status"] = "running"
        else:
            update["error"] = _error_info(
                "SPENDING_TOOL_FAILED",
                tool_result.get("error", "Unknown spending tool error"),
                recoverable=True,
            )
            update["workflow_status"] = "failed"
            update["tool_results"] = [
                {
                    "tool_name": tool_result.get("tool", "spending_tool"),
                    "success": False,
                    "result": None,
                    "error": tool_result.get("error", "Unknown error"),
                    "executed_at": _now_iso(),
                }
            ]

        return update

    return spending_watch_node


# ---------------------------------------------------------------------------
# Proposal building (for add/update expense approval workflow)
# ---------------------------------------------------------------------------

def _build_add_expense_proposal(
    decision: SpendingWatchOutput,
    tool_data: dict[str, Any],
) -> Optional[Proposal]:
    """Build a Proposal dict for an add_expense action awaiting approval."""
    if decision.amount is None or decision.category is None or decision.description is None:
        return None

    proposal_data: dict[str, Any] = {
        "amount": decision.amount,
        "category": decision.category,
        "description": decision.description,
        "transaction_type": decision.transaction_type,
    }
    if decision.period_start:
        proposal_data["transaction_date"] = decision.period_start

    # Merge tool result proposal_data if present
    if isinstance(tool_data, dict):
        inner = tool_data.get("proposal_data")
        if isinstance(inner, dict):
            proposal_data.update(inner)

    return Proposal(
        proposal_id="",  # assigned by the approval layer / FastAPI teammate
        proposing_agent="spending_watch",  # type: ignore[assignment]
        target_agent=None,
        action_type="add_expense",  # type: ignore[assignment]
        title=f"Add {decision.transaction_type}: {decision.category}",
        description=(
            f"Add {decision.transaction_type} of {decision.amount} "
            f"in '{decision.category}'."
        ),
        proposal_data=proposal_data,
        currency="INR",
        recommended_action="approve",
        created_at=_now_iso(),
    )


def _build_update_expense_proposal(
    decision: SpendingWatchOutput,
    tool_data: dict[str, Any],
) -> Optional[Proposal]:
    """Build a Proposal dict for an update_expense action awaiting approval."""
    if not decision.description and not decision.amount and not decision.category:
        return None

    proposal_data: dict[str, Any] = {}
    if decision.amount is not None:
        proposal_data["amount"] = decision.amount
    if decision.category is not None:
        proposal_data["category"] = decision.category
    if decision.description is not None:
        proposal_data["description"] = decision.description
    if decision.period_start:
        proposal_data["transaction_date"] = decision.period_start

    if isinstance(tool_data, dict):
        inner = tool_data.get("proposal_data")
        if isinstance(inner, dict):
            proposal_data.update(inner)

    return Proposal(
        proposal_id="",
        proposing_agent="spending_watch",  # type: ignore[assignment]
        target_agent=None,
        action_type="update_expense",  # type: ignore[assignment]
        title=f"Update expense: {decision.category or 'unspecified'}",
        description="Update existing expense with provided changes.",
        proposal_data=proposal_data,
        currency="INR",
        recommended_action="approve",
        created_at=_now_iso(),
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _now_iso() -> str:
    """Return current UTC timestamp as ISO-8601 string."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _error_info(
    code: str,
    message: str,
    *,
    agent: str = "spending_watch",
    recoverable: bool = True,
) -> ErrorInfo:
    """Build an ErrorInfo dict for state error reporting."""
    return ErrorInfo(
        code=code,
        message=message,
        agent=agent,  # type: ignore[arg-type]
        occurred_at=_now_iso(),
        recoverable=recoverable,
    )


def _next_action_for_decision(decision: SpendingWatchOutput) -> str:
    """Map a SpendingWatch decision to the next workflow action name."""
    if decision.needs_clarification:
        return "request_clarification"
    mapping: dict[str, str] = {
        "analyze_spending": "analyze_spending",
        "top_categories": "top_categories",
        "spending_trends": "spending_trends",
        "budget_comparison": "budget_comparison",
        "add_expense": "add_expense",
        "update_expense": "update_expense",
        "general": "general_response",
    }
    return mapping.get(decision.action_type, "general_response")
