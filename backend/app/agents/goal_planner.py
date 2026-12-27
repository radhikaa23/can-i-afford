"""
Goal Planner Agent for TaskPilot Finance AI.

Fetches the user's active financial goals, classifies the user's request
within the goal domain (create, analyze, prioritize, savings plan),
calls the appropriate existing goal tool, and writes structured results
into FinanceState.

For goal creation, the agent emits a proposal and sets workflow_status to
"waiting_for_approval" — it never persists directly. LangGraph handles
routing to the approval/reply nodes.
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
    Proposal,
    ActionType,
)
from app.integrations.sarvam.model_factory import get_chat_model


# ---------------------------------------------------------------------------
# Structured output schema
# ---------------------------------------------------------------------------

class GoalPlannerOutput(BaseModel):
    """Structured decision produced by the Goal Planner agent."""

    action_type: str = Field(
        description="One of: create_goal, analyze_goal, prioritize_goals, calculate_savings_plan, general."
    )
    goal_title: Optional[str] = Field(
        default=None,
        description="Title/name of the goal (for create_goal or analyze_goal)."
    )
    target_amount: Optional[str] = Field(
        default=None,
        description="Target goal amount as a Decimal-compatible string."
    )
    current_amount: Optional[str] = Field(
        default=None,
        description="Current amount saved so far as a Decimal-compatible string."
    )
    deadline: Optional[str] = Field(
        default=None,
        description="Target deadline as ISO-8601 date string (YYYY-MM-DD)."
    )
    monthly_savings: Optional[str] = Field(
        default=None,
        description="Available monthly savings as a Decimal-compatible string."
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

GOAL_PLANNER_SYSTEM_PROMPT = """\
You are the Goal Planner agent for TaskPilot Finance AI, a personal finance assistant.

Your job is to help users with savings goals: creating goals, analyzing progress,
calculating required monthly savings, and prioritizing multiple goals.

## Available context
The system has already fetched the user's active goals. A summary is provided below
the user message. Use this to determine what already exists and what is missing.

## Action types
- create_goal: User wants to create a new savings goal. Needs: goal title, target amount,
  and optionally deadline or monthly savings.
- analyze_goal: User wants to analyze an existing goal's progress, feasibility, or timeline.
- prioritize_goals: User wants to rank/prioritize multiple goals and distribute savings.
- calculate_savings_plan: User wants to know how much to save monthly to reach a goal.
- general: Greetings or questions that do not fit the above.

## Instructions
1. Read the user's latest message carefully.
2. Review the available active goals summary.
3. Classify the action_type.
4. Extract goal_title, target_amount, current_amount, deadline, monthly_savings if mentioned.
5. If required information is missing AND not available from context, set needs_clarification=true
   and write a clear clarification_question.
6. Provide a brief reasoning.
7. Output ONLY structured data matching the schema. Do not add extra text.

## Monetary values
All monetary values must be strings (e.g. "100000.00"), never floats.
"""


# ---------------------------------------------------------------------------
# LLM structured-output helper (with JSON fallback)
# ---------------------------------------------------------------------------

def _get_structured_llm() -> Runnable:
    """Return a LangChain runnable that yields GoalPlannerOutput."""
    model = get_chat_model()
    return model.with_structured_output(GoalPlannerOutput)


def _invoke_structured(messages: list[AnyMessage]) -> GoalPlannerOutput:
    """Invoke the LLM and return a validated GoalPlannerOutput.

    Tries native structured output first; falls back to prompting for raw JSON
    and parsing with Pydantic if structured output is unsupported or fails.
    """
    model = get_chat_model()
    try:
        structured = model.with_structured_output(GoalPlannerOutput)
        result = structured.invoke(messages)
        if isinstance(result, GoalPlannerOutput):
            return result
        if isinstance(result, dict):
            return GoalPlannerOutput.model_validate(result)
        content = getattr(result, "content", str(result))
        return GoalPlannerOutput.model_validate_json(str(content))
    except Exception:
        json_messages = list(messages) + [
            HumanMessage(
                content="Respond with ONLY valid JSON matching the requested schema. No extra text."
            )
        ]
        result = model.invoke(json_messages)
        content = getattr(result, "content", str(result))
        return GoalPlannerOutput.model_validate_json(str(content))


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
            "error": f"Tool '{name}' not bound to goal planner node.",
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


def _build_goals_summary(goals: list[dict] | None) -> str:
    """Build a text summary of active goals for the LLM context."""
    if not goals:
        return "No active goals found."

    lines: list[str] = []
    for g in goals:
        title = g.get("title", "Untitled")
        target = g.get("target_amount", "0")
        current = g.get("current_amount", "0")
        status = g.get("status", "unknown")
        deadline = g.get("deadline", "no deadline")
        lines.append(
            f"- {title}: target={target}, current={current}, "
            f"status={status}, deadline={deadline}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Node factory
# ---------------------------------------------------------------------------

def create_goal_planner_node(goal_tools: list[StructuredTool]) -> Callable[[FinanceState], dict[str, Any]]:
    """Create a Goal Planner LangGraph node bound to user-scoped goal tools.

    The node:
    1. Fetches active goals via get_active_goals tool.
    2. Invokes Sarvam to classify the goal-domain action and extract parameters.
    3. Calls the matching existing goal tool (calculate_goal_progress,
       evaluate_goal_feasibility, calculate_goal_saving_plan,
       prioritize_financial_goals, generate_goal_plan, get_goal_insights).
    4. Writes results into FinanceState. For create_goal, emits a proposal
       and sets workflow_status to "waiting_for_approval".

    Args:
        goal_tools: User-scoped goal tools from build_agent_tools("goal_planner", ...).

    Returns:
        A LangGraph node function (state: FinanceState) -> dict.
    """

    def goal_planner_node(state: FinanceState) -> dict[str, Any]:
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
        # STEP 1: Fetch active goals from the database
        # ------------------------------------------------------------------
        envelope = _call_tool(goal_tools, "get_active_goals", {})
        data = _extract_ok_data(envelope)
        goals: list[dict] = data if isinstance(data, list) else []
        goals_summary = _build_goals_summary(goals)

        # ------------------------------------------------------------------
        # STEP 2: Invoke Sarvam to classify the goal-domain action
        # ------------------------------------------------------------------
        llm_messages: list[AnyMessage] = [
            SystemMessage(content=GOAL_PLANNER_SYSTEM_PROMPT),
            HumanMessage(
                content=(
                    f"User message: {latest_user_content}\n\n"
                    f"Active goals:\n{goals_summary}"
                )
            ),
        ] + messages

        try:
            decision = _invoke_structured(llm_messages)
        except Exception as exc:  # noqa: BLE001
            return {
                "error": _error_info(
                    "LLM_GOAL_PLANNER_FAILED",
                    str(exc),
                    recoverable=True,
                ),
                "workflow_status": "failed",
            }

        # ------------------------------------------------------------------
        # STEP 3: Build base state update
        # ------------------------------------------------------------------
        update: dict[str, Any] = {
            "intent": "goal",  # type: ignore[assignment]  # 'goal' is a valid Intent
            "active_agent": "goal_planner",  # type: ignore[assignment]  # valid AgentName
            "next_action": _next_action_for_decision(decision),
            "required_data": [],
            "missing_data": [],
            "updated_at": _now_iso(),
        }

        # Persist fetched goals into state
        update["goals"] = goals

        # ------------------------------------------------------------------
        # STEP 4: Clarification branch
        # ------------------------------------------------------------------
        if decision.needs_clarification:
            update["pending_question"] = (
                decision.clarification_question
                or "Could you provide more details about your goal?"
            )
            update["workflow_status"] = "waiting_for_clarification"
            return update

        # ------------------------------------------------------------------
        # STEP 5: Dispatch to the appropriate existing goal tool
        # ------------------------------------------------------------------
        action = decision.action_type.strip().lower()
        tool_result: dict[str, Any] = {"ok": False, "data": None, "error": "unknown action"}

        if action == "create_goal":
            tool_result = _handle_create_goal(goal_tools, decision, state)
        elif action == "analyze_goal":
            tool_result = _handle_analyze_goal(goal_tools, decision, goals)
        elif action == "prioritize_goals":
            tool_result = _handle_prioritize_goals(goal_tools, decision, goals)
        elif action == "calculate_savings_plan":
            tool_result = _handle_calculate_savings_plan(goal_tools, decision)
        else:
            # general goal query — just acknowledge
            tool_result = {
                "ok": True,
                "tool": "general_goal_response",
                "data": {
                    "message": "I can help you create, analyze, prioritize, or plan savings goals. "
                               "What would you like to do?",
                },
                "error": None,
            }

        # ------------------------------------------------------------------
        # STEP 6: Merge tool result into state update
        # ------------------------------------------------------------------
        if tool_result.get("ok"):
            update["tool_results"] = [
                {
                    "tool_name": tool_result.get("tool", "goal_tool"),
                    "success": True,
                    "result": str(tool_result.get("data")),
                    "error": None,
                    "executed_at": _now_iso(),
                }
            ]

            # For create_goal, emit a proposal awaiting approval
            if action == "create_goal":
                proposal = _build_create_goal_proposal(decision, tool_result.get("data"))
                if proposal is not None:
                    update["proposal"] = proposal
                    update["workflow_status"] = "waiting_for_approval"
                else:
                    update["workflow_status"] = "running"
            else:
                update["workflow_status"] = "running"
        else:
            update["error"] = _error_info(
                "GOAL_TOOL_FAILED",
                tool_result.get("error", "Unknown goal tool error"),
                recoverable=True,
            )
            update["workflow_status"] = "failed"
            update["tool_results"] = [
                {
                    "tool_name": tool_result.get("tool", "goal_tool"),
                    "success": False,
                    "result": None,
                    "error": tool_result.get("error", "Unknown error"),
                    "executed_at": _now_iso(),
                }
            ]

        return update

    return goal_planner_node


# ---------------------------------------------------------------------------
# Action handlers — delegate to existing goal tools
# ---------------------------------------------------------------------------

def _handle_create_goal(
    goal_tools: list[StructuredTool],
    decision: GoalPlannerOutput,
    state: FinanceState,
) -> dict[str, Any]:
    """Handle create_goal: call generate_goal_plan tool with extracted params."""
    # Build params for generate_goal_plan
    params: dict[str, Any] = {}

    if decision.target_amount is not None:
        params["target_amount"] = decision.target_amount
    if decision.current_amount is not None:
        params["current_savings"] = decision.current_amount
    if decision.deadline is not None:
        params["target_date"] = decision.deadline
    if decision.monthly_savings is not None:
        params["available_monthly_savings"] = decision.monthly_savings
    if decision.goal_title is not None:
        params["name"] = decision.goal_title

    # Validate required fields
    if "target_amount" not in params:
        return {
            "ok": False,
            "tool": "generate_goal_plan",
            "data": None,
            "error": "target_amount is required to create a goal.",
        }

    # Call generate_goal_plan (custom goal path)
    envelope = _call_tool(goal_tools, "generate_goal_plan", {
        "template_id": None,
        "params": None,
        "name": params.get("name"),
        "target_amount": params.get("target_amount"),
        "current_savings": params.get("current_savings", "0"),
        "target_date": params.get("target_date"),
        "available_monthly_savings": params.get("available_monthly_savings"),
        "additional_costs": "0",
        "notes": None,
        "as_of_date": None,
    })
    return envelope


def _handle_analyze_goal(
    goal_tools: list[StructuredTool],
    decision: GoalPlannerOutput,
    goals: list[dict],
) -> dict[str, Any]:
    """Handle analyze_goal: find matching goal and call get_goal_insights."""
    # Find the goal matching the title
    target_goal: Optional[dict] = None
    if decision.goal_title is not None:
        title_lower = decision.goal_title.strip().lower()
        for g in goals:
            if g.get("title", "").strip().lower() == title_lower:
                target_goal = g
                break

    if target_goal is None:
        if goals:
            target_goal = goals[0]  # analyze the first/primary goal
        else:
            return {
                "ok": False,
                "tool": "get_goal_insights",
                "data": None,
                "error": "No active goals found to analyze.",
            }

    # Build the goal dict for get_goal_insights
    goal_dict: dict[str, Any] = {
        "goal_id": target_goal.get("id"),
        "name": target_goal.get("title"),
        "target_amount": target_goal.get("target_amount", "0"),
        "current_savings": target_goal.get("current_amount", "0"),
    }
    if target_goal.get("deadline"):
        goal_dict["target_date"] = target_goal["deadline"]

    envelope = _call_tool(goal_tools, "get_goal_insights", {
        "goal": goal_dict,
        "available_monthly_savings": decision.monthly_savings,
        "previous_required_monthly": None,
        "expected_progress_pct": None,
        "as_of_date": None,
        "approaching_days": 30,
        "currency": "INR",
    })
    return envelope


def _handle_prioritize_goals(
    goal_tools: list[StructuredTool],
    decision: GoalPlannerOutput,
    goals: list[dict],
) -> dict[str, Any]:
    """Handle prioritize_goals: call prioritize_financial_goals tool."""
    if not goals:
        return {
            "ok": True,
            "tool": "prioritize_financial_goals",
            "data": {
                "priorities": [],
                "distribution": None,
                "message": "No active goals to prioritize.",
            },
            "error": None,
        }

    envelope = _call_tool(goal_tools, "prioritize_financial_goals", {
        "goals": goals,
        "available_monthly_savings": decision.monthly_savings,
        "strategy": "priority",
        "as_of_date": None,
    })
    return envelope


def _handle_calculate_savings_plan(
    goal_tools: list[StructuredTool],
    decision: GoalPlannerOutput,
) -> dict[str, Any]:
    """Handle calculate_savings_plan: call calculate_goal_saving_plan tool."""
    if decision.target_amount is None:
        return {
            "ok": False,
            "tool": "calculate_goal_saving_plan",
            "data": None,
            "error": "target_amount is required to calculate a savings plan.",
        }

    envelope = _call_tool(goal_tools, "calculate_goal_saving_plan", {
        "target_amount": decision.target_amount,
        "current_amount": decision.current_amount or "0",
        "months": None,
        "target_date": decision.deadline,
        "as_of_date": None,
    })
    return envelope


# ---------------------------------------------------------------------------
# Proposal building (for create_goal approval workflow)
# ---------------------------------------------------------------------------

def _build_create_goal_proposal(
    decision: GoalPlannerOutput,
    tool_data: Any,
) -> Optional[Proposal]:
    """Build a Proposal dict for a create_goal action awaiting approval.

    Returns None if insufficient data to build a proposal.
    """
    if decision.target_amount is None or decision.goal_title is None:
        return None

    proposal_data: dict[str, Any] = {
        "title": decision.goal_title,
        "target_amount": decision.target_amount,
    }
    if decision.current_amount is not None:
        proposal_data["current_amount"] = decision.current_amount
    if decision.deadline is not None:
        proposal_data["deadline"] = decision.deadline
    if decision.monthly_savings is not None:
        proposal_data["available_monthly_savings"] = decision.monthly_savings

    # Include tool result data if available
    if isinstance(tool_data, dict):
        # Extract useful fields from the tool result for the dashboard
        for key in ("template_id", "name", "target_amount", "current_savings",
                    "remaining_amount", "progress_pct", "required_monthly_saving",
                    "target_date", "feasibility_status", "is_completed"):
            if key in tool_data and tool_data[key] is not None:
                proposal_data[key] = tool_data[key]

    return Proposal(
        proposal_id="",  # assigned by the approval layer / FastAPI teammate
        proposing_agent="goal_planner",  # type: ignore[assignment]
        target_agent=None,
        action_type="create_goal",  # type: ignore[assignment]
        title=f"Create goal: {decision.goal_title}",
        description=(
            f"Create savings goal '{decision.goal_title}' with target "
            f"{decision.target_amount}"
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
    agent: str = "goal_planner",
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


def _next_action_for_decision(decision: GoalPlannerOutput) -> str:
    """Map a GoalPlanner decision to the next workflow action name."""
    if decision.needs_clarification:
        return "request_clarification"
    action = decision.action_type.strip().lower()
    mapping: dict[str, str] = {
        "create_goal": "create_goal",
        "analyze_goal": "analyze_goal",
        "prioritize_goals": "prioritize_goals",
        "calculate_savings_plan": "calculate_savings_plan",
        "general": "general_response",
    }
    return mapping.get(action, "general_response")
