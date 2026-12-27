"""
Purchase Advisor Agent for TaskPilot Finance AI.

Evaluates purchase affordability, EMI, loans, down payments, and purchase
impact using existing purchase and budget tools. Writes structured results
into FinanceState. For confirmed purchase plans, emits a proposal and sets
workflow_status to "waiting_for_approval" — the agent never persists directly.
"""

from __future__ import annotations

from datetime import datetime, timezone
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

class PurchaseAdvisorOutput(BaseModel):
    """Structured decision produced by the Purchase Advisor agent."""

    action_type: Literal[
        "evaluate_affordability",
        "calculate_emi",
        "generate_purchase_plan",
        "general",
    ] = Field(
        description="Type of purchase analysis to perform."
    )
    item_name: Optional[str] = Field(
        default=None,
        description="Name of the item being considered for purchase."
    )
    purchase_price: Optional[str] = Field(
        default=None,
        description="Total purchase price as a Decimal-compatible string."
    )
    current_savings: Optional[str] = Field(
        default=None,
        description="Currently available liquid savings as a Decimal-compatible string."
    )
    monthly_income: Optional[str] = Field(
        default=None,
        description="Monthly income as a Decimal-compatible string."
    )
    monthly_expenses: Optional[str] = Field(
        default=None,
        description="Recurring monthly non-debt expenses as a Decimal-compatible string."
    )
    existing_monthly_debt: Optional[str] = Field(
        default="0",
        description="Existing monthly debt obligations as a Decimal-compatible string."
    )
    down_payment: Optional[str] = Field(
        default="0",
        description="Down payment amount as a Decimal-compatible string."
    )
    proposed_emi: Optional[str] = Field(
        default="0",
        description="Proposed monthly EMI as a Decimal-compatible string."
    )
    tenure_months: Optional[int] = Field(
        default=None,
        description="Loan tenure in months (positive integer)."
    )
    annual_interest_rate: Optional[str] = Field(
        default="0",
        description="Annual interest rate percentage as a Decimal-compatible string."
    )
    payment_mode: Literal["cash", "financed"] = Field(
        default="financed",
        description="Payment mode: 'cash' or 'financed'."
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

PURCHASE_ADVISOR_SYSTEM_PROMPT = """\
You are the Purchase Advisor agent for TaskPilot Finance AI, a personal finance assistant.

Your job is to help users evaluate whether they can afford a purchase, calculate
EMI and loan details, and generate complete purchase plans.

## Available context
The system has already fetched the user's financial context (profile, expenses).
A summary is provided below the user message. Use this to fill in missing values
like monthly_income and monthly_expenses when the user does not provide them.

## Action types
- evaluate_affordability: Check whether a purchase is affordable given savings,
  income, expenses, debt, and optional EMI. Needs: purchase_price, and ideally
  current_savings, monthly_income, monthly_expenses.
- calculate_emi: Calculate down payment, loan amount, monthly EMI, total repayment,
  and total interest. Needs: purchase_price, tenure_months, and optionally
  down_payment, annual_interest_rate.
- generate_purchase_plan: Generate a complete purchase plan including loan breakdown,
  affordability evaluation, and financial impact. Needs: purchase_price,
  monthly_income, monthly_expenses, and optionally down payment, tenure, interest rate.
- general: Greetings or questions that do not fit the above.

## Instructions
1. Read the user's latest message carefully.
2. Review the available financial context to see what data already exists
   (monthly_income from profile, monthly_expenses from expenses).
3. Classify the action_type.
4. Extract item_name, purchase_price, current_savings, monthly_income,
   monthly_expenses, existing_monthly_debt, down_payment, proposed_emi,
   tenure_months, annual_interest_rate, payment_mode if mentioned or available.
5. For generate_purchase_plan, monthly_income and monthly_expenses are required.
   If missing from both the message and context, set needs_clarification=true.
6. For evaluate_affordability, purchase_price is required. If missing, set
   needs_clarification=true.
7. For calculate_emi, purchase_price and tenure_months are required.
   If missing, set needs_clarification=true.
8. Provide a brief reasoning.
9. Output ONLY structured data matching the schema. Do not add extra text.

## Monetary values
All monetary values must be strings (e.g. "150000.00"), never floats.
"""


# ---------------------------------------------------------------------------
# LLM structured-output helper (with JSON fallback)
# ---------------------------------------------------------------------------

def _get_structured_llm() -> Runnable:
    """Return a LangChain runnable that yields PurchaseAdvisorOutput."""
    model = get_chat_model()
    return model.with_structured_output(PurchaseAdvisorOutput)


def _invoke_structured(messages: list[AnyMessage]) -> PurchaseAdvisorOutput:
    """Invoke the LLM and return a validated PurchaseAdvisorOutput.

    Tries native structured output first; falls back to prompting for raw JSON
    and parsing with Pydantic if structured output is unsupported or fails.
    """
    model = get_chat_model()
    try:
        structured = model.with_structured_output(PurchaseAdvisorOutput)
        result = structured.invoke(messages)
        if isinstance(result, PurchaseAdvisorOutput):
            return result
        if isinstance(result, dict):
            return PurchaseAdvisorOutput.model_validate(result)
        content = getattr(result, "content", str(result))
        return PurchaseAdvisorOutput.model_validate_json(str(content))
    except Exception:
        json_messages = list(messages) + [
            HumanMessage(
                content="Respond with ONLY valid JSON matching the requested schema. No extra text."
            )
        ]
        result = model.invoke(json_messages)
        content = getattr(result, "content", str(result))
        return PurchaseAdvisorOutput.model_validate_json(str(content))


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
            "error": f"Tool '{name}' not bound to purchase advisor node.",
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
    profile: Optional[dict],
    expenses: Optional[list[dict]],
) -> str:
    """Build a text summary of available financial context for the LLM."""
    lines: list[str] = []

    if profile:
        income = profile.get("monthly_income", "unknown")
        currency = profile.get("currency", "INR")
        lines.append(f"- Profile: monthly_income={income}, currency={currency} (AVAILABLE)")
    else:
        lines.append("- Profile: NOT AVAILABLE")

    if expenses is not None:
        lines.append(f"- Expenses: {len(expenses)} transaction(s) (AVAILABLE)")
    else:
        lines.append("- Expenses: NOT AVAILABLE")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Node factory
# ---------------------------------------------------------------------------

def create_purchase_advisor_node(purchase_tools: list[StructuredTool]) -> Callable[[FinanceState], dict[str, Any]]:
    """Create a Purchase Advisor LangGraph node bound to user-scoped tools.

    The node:
    1. Fetches financial context (profile, expenses) from bound tools.
    2. Invokes Sarvam to classify the purchase-domain action and extract parameters.
    3. Calls the matching existing tool:
       - check_purchase_affordability (evaluate_affordability)
       - calculate_purchase_emi (calculate_emi)
       - generate_purchase_plan (generate_purchase_plan)
    4. Writes results into FinanceState. For generate_purchase_plan with an
       affordable result, emits a proposal and sets workflow_status to
       "waiting_for_approval".

    Args:
        purchase_tools: User-scoped purchase tools from build_agent_tools("purchase_advisor", ...).

    Returns:
        A LangGraph node function (state: FinanceState) -> dict.
    """

    def purchase_advisor_node(state: FinanceState) -> dict[str, Any]:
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
        # STEP 1: Fetch financial context from bound tools
        # ------------------------------------------------------------------
        # Try to get profile and expenses from context tools if available,
        # otherwise use what's already in state.
        profile: Optional[dict] = state.get("profile")
        expenses: Optional[list[dict]] = state.get("expenses")

        # If we have context tools, try to fetch fresh data
        profile_tool = _find_tool(purchase_tools, "get_user_profile")
        expenses_tool = _find_tool(purchase_tools, "get_recent_expenses")

        if profile_tool is not None and profile is None:
            envelope = _call_tool(purchase_tools, "get_user_profile", {})
            data = _extract_ok_data(envelope)
            if isinstance(data, dict):
                profile = data

        if expenses_tool is not None and expenses is None:
            envelope = _call_tool(purchase_tools, "get_recent_expenses", {"limit": 50})
            data = _extract_ok_data(envelope)
            if isinstance(data, list):
                expenses = data

        context_summary = _build_context_summary(profile, expenses)

        # Extract income/expenses from context for default values
        context_income: Optional[str] = None
        context_expenses_total: Optional[str] = None
        if profile:
            context_income = profile.get("monthly_income")
        if expenses:
            from decimal import Decimal
            total = Decimal("0")
            for e in expenses:
                if e.get("transaction_type", "expense") == "expense":
                    try:
                        total += Decimal(str(e.get("amount", "0")))
                    except Exception:
                        pass
            if total > 0:
                context_expenses_total = str(total)

        # ------------------------------------------------------------------
        # STEP 2: Invoke Sarvam to classify the purchase-domain action
        # ------------------------------------------------------------------
        llm_messages: list[AnyMessage] = [
            SystemMessage(content=PURCHASE_ADVISOR_SYSTEM_PROMPT),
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
                    "LLM_PURCHASE_ADVISOR_FAILED",
                    str(exc),
                    recoverable=True,
                ),
                "workflow_status": "failed",
            }

        # ------------------------------------------------------------------
        # STEP 3: Build base state update
        # ------------------------------------------------------------------
        update: dict[str, Any] = {
            "intent": "purchase",  # type: ignore[assignment]  # 'purchase' is a valid Intent
            "active_agent": "purchase_advisor",  # type: ignore[assignment]  # valid AgentName
            "next_action": _next_action_for_decision(decision),
            "required_data": [],
            "missing_data": [],
            "updated_at": _now_iso(),
        }

        # Build PurchaseInfo for state
        purchase_info: dict[str, Any] = {}
        if decision.item_name is not None:
            purchase_info["item_name"] = decision.item_name
        if decision.purchase_price is not None:
            purchase_info["estimated_cost"] = decision.purchase_price
        purchase_info["currency"] = "INR"
        purchase_info["considered_by"] = "purchase_advisor"
        purchase_info["created_at"] = _now_iso()
        purchase_info["user_question"] = latest_user_content

        update["purchase"] = purchase_info

        # ------------------------------------------------------------------
        # STEP 4: Clarification branch
        # ------------------------------------------------------------------
        if decision.needs_clarification:
            update["pending_question"] = (
                decision.clarification_question
                or "Could you provide more details about the purchase?"
            )
            update["workflow_status"] = "waiting_for_clarification"
            return update

        # ------------------------------------------------------------------
        # STEP 5: Dispatch to the appropriate existing purchase/budget tool
        # ------------------------------------------------------------------
        action = decision.action_type
        tool_result: dict[str, Any] = {"ok": False, "data": None, "error": "unknown action"}

        # Prepare common values with context fallbacks
        monthly_income = decision.monthly_income or context_income or "0"
        monthly_expenses = decision.monthly_expenses or context_expenses_total or "0"

        if action == "evaluate_affordability":
            if decision.purchase_price is None:
                tool_result = {
                    "ok": False,
                    "tool": "check_purchase_affordability",
                    "data": None,
                    "error": "purchase_price is required to evaluate affordability.",
                }
            else:
                tool_result = _call_tool(purchase_tools, "check_purchase_affordability", {
                    "purchase_price": decision.purchase_price,
                    "current_savings": decision.current_savings or "0",
                    "monthly_income": monthly_income,
                    "monthly_expenses": monthly_expenses,
                    "existing_monthly_debt": decision.existing_monthly_debt or "0",
                    "down_payment": decision.down_payment or "0",
                    "proposed_emi": decision.proposed_emi or "0",
                    "min_emergency_buffer": "0",
                })

        elif action == "calculate_emi":
            if decision.purchase_price is None or decision.tenure_months is None:
                tool_result = {
                    "ok": False,
                    "tool": "calculate_purchase_emi",
                    "data": None,
                    "error": "purchase_price and tenure_months are required to calculate EMI.",
                }
            else:
                tool_result = _call_tool(purchase_tools, "calculate_purchase_emi", {
                    "purchase_price": decision.purchase_price,
                    "tenure_months": decision.tenure_months,
                    "annual_interest_rate": decision.annual_interest_rate or "0",
                    "down_payment_amount": decision.down_payment,
                    "down_payment_pct": None,
                })

        elif action == "generate_purchase_plan":
            if decision.purchase_price is None or monthly_income == "0":
                tool_result = {
                    "ok": False,
                    "tool": "generate_purchase_plan",
                    "data": None,
                    "error": "purchase_price and monthly_income are required to generate a purchase plan.",
                }
            else:
                tool_result = _call_tool(purchase_tools, "generate_purchase_plan", {
                    "purchase_name": decision.item_name or "Purchase",
                    "purchase_price": decision.purchase_price,
                    "current_savings": decision.current_savings or "0",
                    "monthly_income": monthly_income,
                    "monthly_expenses": monthly_expenses,
                    "existing_monthly_debt": decision.existing_monthly_debt or "0",
                    "purchase_type": "general",
                    "payment_mode": decision.payment_mode,
                    "down_payment_amount": decision.down_payment,
                    "down_payment_pct": None,
                    "annual_interest_rate": decision.annual_interest_rate or "0",
                    "tenure_months": decision.tenure_months,
                    "min_emergency_buffer": "0",
                })

        else:
            # general purchase query
            tool_result = {
                "ok": True,
                "tool": "general_purchase_response",
                "data": {
                    "message": "I can help you evaluate purchase affordability, calculate EMI, "
                               "or generate a complete purchase plan. What would you like to know?",
                },
                "error": None,
            }

        # ------------------------------------------------------------------
        # STEP 6: Merge tool result into state update
        # ------------------------------------------------------------------
        if tool_result.get("ok"):
            update["tool_results"] = [
                {
                    "tool_name": tool_result.get("tool", "purchase_tool"),
                    "success": True,
                    "result": str(tool_result.get("data")),
                    "error": None,
                    "executed_at": _now_iso(),
                }
            ]

            # For generate_purchase_plan with affordable result, emit proposal
            if action == "generate_purchase_plan":
                data = tool_result.get("data")
                if isinstance(data, dict) and data.get("affordability", {}).get("affordable"):
                    proposal = _build_purchase_plan_proposal(decision, data)
                    if proposal is not None:
                        update["proposal"] = proposal
                        update["workflow_status"] = "waiting_for_approval"
                    else:
                        update["workflow_status"] = "running"
                else:
                    update["workflow_status"] = "running"
            else:
                update["workflow_status"] = "running"
        else:
            update["error"] = _error_info(
                "PURCHASE_TOOL_FAILED",
                tool_result.get("error", "Unknown purchase tool error"),
                recoverable=True,
            )
            update["workflow_status"] = "failed"
            update["tool_results"] = [
                {
                    "tool_name": tool_result.get("tool", "purchase_tool"),
                    "success": False,
                    "result": None,
                    "error": tool_result.get("error", "Unknown error"),
                    "executed_at": _now_iso(),
                }
            ]

        return update

    return purchase_advisor_node


# ---------------------------------------------------------------------------
# Proposal building (for generate_purchase_plan approval workflow)
# ---------------------------------------------------------------------------

def _build_purchase_plan_proposal(
    decision: PurchaseAdvisorOutput,
    tool_data: dict[str, Any],
) -> Optional[Proposal]:
    """Build a Proposal dict for a generate_purchase_plan action awaiting approval.

    Returns None if insufficient data to build a proposal.
    """
    if decision.purchase_price is None or decision.item_name is None:
        return None

    affordability = tool_data.get("affordability", {}) if isinstance(tool_data, dict) else {}
    impact = tool_data.get("impact", {}) if isinstance(tool_data, dict) else {}

    proposal_data: dict[str, Any] = {
        "item_name": decision.item_name,
        "purchase_price": decision.purchase_price,
        "payment_mode": decision.payment_mode,
    }
    if decision.down_payment is not None:
        proposal_data["down_payment"] = decision.down_payment
    if decision.tenure_months is not None:
        proposal_data["tenure_months"] = decision.tenure_months
    if decision.annual_interest_rate is not None:
        proposal_data["annual_interest_rate"] = decision.annual_interest_rate

    # Include tool result data for dashboard (loan summary lives at top level of tool_data)
    for key in ("loan_amount", "monthly_emi", "total_repayment", "total_interest",
                "remaining_savings", "remaining_monthly_cashflow"):
        if key in tool_data and tool_data[key] is not None:
            proposal_data[key] = tool_data[key]
        elif key in affordability and affordability[key] is not None:
            proposal_data[key] = affordability[key]
        elif key in impact and impact[key] is not None:
            proposal_data[key] = impact[key]

    proposal_data["affordable"] = affordability.get("affordable", False)

    return Proposal(
        proposal_id="",  # assigned by the approval layer / FastAPI teammate
        proposing_agent="purchase_advisor",  # type: ignore[assignment]
        target_agent=None,
        action_type="generate_purchase_plan",  # type: ignore[assignment]
        title=f"Confirm purchase plan: {decision.item_name}",
        description=(
            f"Purchase plan for '{decision.item_name}' at {decision.purchase_price} "
            f"({decision.payment_mode})."
        ),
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
    agent: str = "purchase_advisor",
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


def _next_action_for_decision(decision: PurchaseAdvisorOutput) -> str:
    """Map a PurchaseAdvisor decision to the next workflow action name."""
    if decision.needs_clarification:
        return "request_clarification"
    mapping: dict[str, str] = {
        "evaluate_affordability": "evaluate_affordability",
        "calculate_emi": "calculate_emi",
        "generate_purchase_plan": "generate_purchase_plan",
        "general": "general_response",
    }
    return mapping.get(decision.action_type, "general_response")
