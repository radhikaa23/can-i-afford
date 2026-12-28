"""
Coordinator Agent for TaskPilot Finance AI.

Classifies user intent, detects missing information, decides whether
clarification is needed, retrieves relevant financial context through
existing context tools, and emits structured routing information into
FinanceState.

The Coordinator fetches available financial context BEFORE the clarification
decision, so it only asks the user for data that is genuinely missing.

The Coordinator never calls other agents directly; LangGraph handles routing
based on the routing decision written into state.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable, Optional

from langchain_core.messages import AnyMessage, HumanMessage, SystemMessage
from langchain_core.tools import StructuredTool
from langchain_core.runnables import Runnable
from pydantic import BaseModel, Field

from app.agents.state import (
    FinanceState,
    AgentName,
    ErrorInfo,
    Intent,
)
from app.integrations.sarvam.model_factory import get_chat_model


# ---------------------------------------------------------------------------
# Structured output schema
# ---------------------------------------------------------------------------

class CoordinatorRoutingOutput(BaseModel):
    """Structured routing decision produced by the Coordinator agent."""

    intent: Intent = Field(
        description="Classified user intent: budget, goal, purchase, spending, or general."
    )
    needs_clarification: bool = Field(
        description="Whether the user request is missing required information."
    )
    clarification_question: Optional[str] = Field(
        default=None,
        description="Question to ask the user when clarification is needed.",
    )
    required_data: list[str] = Field(
        default_factory=list,
        description="Data categories required to fulfill the request.",
    )
    missing_data: list[str] = Field(
        default_factory=list,
        description="Data categories not yet available in state or database.",
    )
    routing_agent: AgentName = Field(
        description="Which specialist agent should handle this request, or 'coordinator' for general/clarification."
    )
    reasoning: str = Field(
        description="Short explanation of the routing decision."
    )
    context_sections: list[str] = Field(
        default_factory=list,
        description="Which financial context sections were fetched: profile, budgets, expenses, goals.",
    )


# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------

COORDINATOR_SYSTEM_PROMPT = """\
You are the Coordinator agent for TaskPilot Finance AI, a personal finance assistant.

Your job is to understand the user's request, classify their intent, detect missing
information, and decide how to route the request. You do not execute financial
calculations yourself; you route to specialist agents and retrieve context.

## Intents
- budget: Budget allocation, budget health, safe-to-spend, budgeting strategies.
- goal: Savings goals, target amounts, deadlines, monthly savings plans.
- purchase: Affordability, EMI, loans, down payments, purchase impact.
- spending: Expense analysis, spending trends, top categories, budget comparison.
- general: Greetings, help, or questions that do not fit the above intents.

## Routing agents
- coordinator: Handle general queries directly, or when clarification is needed.
- goal_planner: For goal-related requests.
- purchase_advisor: For purchase-related requests.
- spending_watch: For spending-related requests.

## Available context
The system has already fetched the user's financial context from the database.
A summary of what is available is provided below the user message. Use this to
determine what data is genuinely missing before setting needs_clarification=true.
Do not ask the user for data that is already available.

## Instructions
1. Read the user's latest message carefully.
2. Review the available context summary to see what data already exists.
3. Classify the intent. If ambiguous or missing key details NOT in context, set needs_clarification=true.
4. Identify what data is required (required_data) and what is genuinely missing (missing_data).
5. Choose the routing_agent. For general queries or clarification, route to "coordinator".
6. Choose context_sections relevant to the intent (from what was fetched).
7. Provide a brief reasoning.
8. If clarification is needed, write a clear clarification_question for only the missing data.

Output ONLY structured data matching the schema. Do not add extra text.
"""


# ---------------------------------------------------------------------------
# LLM structured-output helper (with JSON fallback)
# ---------------------------------------------------------------------------

def _get_structured_llm() -> Runnable:
    """Return a LangChain runnable that yields CoordinatorRoutingOutput."""
    model = get_chat_model()
    return model.with_structured_output(CoordinatorRoutingOutput)


def _invoke_structured(messages: list[AnyMessage]) -> CoordinatorRoutingOutput:
    """Invoke the LLM and return a validated CoordinatorRoutingOutput.

    Tries native structured output first; falls back to prompting for raw JSON
    and parsing with Pydantic if structured output is unsupported or fails.
    """
    model = get_chat_model()
    try:
        structured = model.with_structured_output(CoordinatorRoutingOutput)
        result = structured.invoke(messages)
        if isinstance(result, CoordinatorRoutingOutput):
            return result
        if isinstance(result, dict):
            return CoordinatorRoutingOutput.model_validate(result)
        content = getattr(result, "content", str(result))
        return CoordinatorRoutingOutput.model_validate_json(str(content))
    except Exception:
        json_messages = list(messages) + [
            HumanMessage(
                content="Respond with ONLY valid JSON matching the requested schema. No extra text."
            )
        ]
        result = model.invoke(json_messages)
        content = getattr(result, "content", str(result))
        return CoordinatorRoutingOutput.model_validate_json(str(content))


# ---------------------------------------------------------------------------
# Bound-tool helpers
# ---------------------------------------------------------------------------

def _find_tool(tools: list[StructuredTool], name: str) -> Optional[StructuredTool]:
    """Find a bound StructuredTool by its registered name."""
    for tool in tools:
        if tool.name == name:
            return tool
    return None


def _call_context_tool(
    tools: list[StructuredTool],
    name: str,
    args: dict[str, Any],
) -> dict[str, Any]:
    """Call a bound context tool and return its envelope dict."""
    tool = _find_tool(tools, name)
    if tool is None:
        return {
            "ok": False,
            "tool": name,
            "data": None,
            "error": f"Tool '{name}' not bound to coordinator node.",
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


def _build_context_summary(data: dict | None) -> str:
    """Build a text summary of available financial context for the LLM."""
    if not data:
        return "No financial context available from the database."

    lines: list[str] = []

    profile = data.get("profile")
    if profile:
        income = profile.get("monthly_income", "unknown")
        currency = profile.get("currency", "INR")
        lines.append(f"- Profile: monthly_income={income}, currency={currency} (AVAILABLE)")
    else:
        lines.append("- Profile: NOT AVAILABLE")

    budgets = data.get("budgets")
    if budgets is not None:
        lines.append(f"- Budgets: {len(budgets)} category budget(s) (AVAILABLE)")
    else:
        lines.append("- Budgets: NOT AVAILABLE")

    expenses = data.get("expenses")
    if expenses is not None:
        lines.append(f"- Expenses: {len(expenses)} transaction(s) (AVAILABLE)")
    else:
        lines.append("- Expenses: NOT AVAILABLE")

    goals = data.get("goals")
    if goals is not None:
        lines.append(f"- Goals: {len(goals)} goal(s) (AVAILABLE)")
    else:
        lines.append("- Goals: NOT AVAILABLE")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Node factory
# ---------------------------------------------------------------------------

def create_coordinator_node(context_tools: list[StructuredTool]) -> Callable[[FinanceState], dict[str, Any]]:
    """Create a Coordinator LangGraph node bound to user-scoped context tools.

    The node:
    1. Fetches available financial context from the database via bound tools.
    2. Invokes Sarvam with the user message + context summary to classify intent
       and decide whether clarification is needed (based on what is actually missing).
    3. Writes routing and context updates into FinanceState.
    """

    def coordinator_node(state: FinanceState) -> dict[str, Any]:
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

        # Clear purchase questions can go straight to the specialist. This
        # avoids a second sequential model round trip while preserving the
        # purchase agent's own financial-context lookup and analysis.
        if _is_clear_purchase_request(latest_user_content):
            return {
                "intent": "purchase",
                "active_agent": "purchase_advisor",
                "next_action": _next_action_for_intent("purchase", False),
                "required_data": [],
                "missing_data": [],
                "updated_at": _now_iso(),
                "workflow_status": "running",
            }

        # ------------------------------------------------------------------
        # STEP 1: Fetch financial context BEFORE the clarification decision
        # ------------------------------------------------------------------
        context_args = {
            "include_profile": True,
            "include_budgets": True,
            "include_expenses": True,
            "include_goals": True,
        }
        envelope = _call_context_tool(
            context_tools, "get_financial_context", context_args
        )
        data = _extract_ok_data(envelope)
        context_summary = _build_context_summary(data)

        # ------------------------------------------------------------------
        # STEP 2: Invoke LLM with context-aware prompt
        # ------------------------------------------------------------------
        llm_messages: list[AnyMessage] = [
            SystemMessage(content=COORDINATOR_SYSTEM_PROMPT),
            HumanMessage(
                content=(
                    f"User message: {latest_user_content}\n\n"
                    f"Available financial context:\n{context_summary}"
                )
            ),
        ] + messages

        try:
            routing = _invoke_structured(llm_messages)
        except Exception as exc:  # noqa: BLE001
            return {
                "error": _error_info(
                    "LLM_ROUTING_FAILED",
                    str(exc),
                    recoverable=True,
                ),
                "workflow_status": "failed",
            }

        # ------------------------------------------------------------------
        # STEP 3: Build state update (context is stored regardless of clarification)
        # ------------------------------------------------------------------
        update: dict[str, Any] = {
            "intent": routing.intent,
            "active_agent": routing.routing_agent,
            "next_action": _next_action_for_intent(
                routing.intent, routing.needs_clarification
            ),
            "required_data": list(routing.required_data),
            "missing_data": list(routing.missing_data),
            "updated_at": _now_iso(),
        }

        # Persist fetched context into state so downstream agents can use it
        # even when the workflow pauses for clarification.
        if isinstance(data, dict):
            if data.get("profile") is not None:
                update["profile"] = data["profile"]
            if data.get("budgets") is not None:
                update["budgets"] = data["budgets"]
            if data.get("expenses") is not None:
                update["expenses"] = data["expenses"]
            if data.get("goals") is not None:
                update["goals"] = data["goals"]

        # ------------------------------------------------------------------
        # STEP 4: Clarification vs. running branch
        # ------------------------------------------------------------------
        if routing.needs_clarification:
            update["pending_question"] = (
                routing.clarification_question
                or "Could you provide more details so I can help?"
            )
            update["workflow_status"] = "waiting_for_clarification"
        else:
            update["workflow_status"] = "running"

        return update

    return coordinator_node


def _is_clear_purchase_request(message: str) -> bool:
    """Recognize explicit purchase/affordability requests for fast routing."""
    cleaned = message.casefold()
    purchase_terms = (
        "afford", "buy ", "purchase", "laptop", "phone", "mobile", "car ",
        "bike", "motorcycle", "emi", "loan", "down payment", "installment",
    )
    return any(term in cleaned for term in purchase_terms)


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
    agent: str = "coordinator",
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


def _next_action_for_intent(intent: Intent, needs_clarification: bool) -> str:
    """Map a classified intent to the next workflow action name."""
    if needs_clarification:
        return "request_clarification"
    mapping: dict[Intent, str] = {
        "budget": "analyze_budget",
        "goal": "create_or_analyze_goal",
        "purchase": "evaluate_purchase_affordability",
        "spending": "analyze_spending",
        "general": "general_response",
    }
    return mapping.get(intent, "general_response")
