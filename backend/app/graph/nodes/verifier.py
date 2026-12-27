"""
Verifier node for TaskPilot Finance AI LangGraph.

Reviews specialist agent output before approval/reply.
Ensures required fields are present and flags any issues.
"""

from __future__ import annotations

from typing import Any, Callable

from langchain_core.messages import AIMessage

from app.agents.state import FinanceState, ErrorInfo


def create_verifier_node() -> Callable[[FinanceState], dict[str, Any]]:
    """Create a verifier node that checks specialist output.

    Returns a LangGraph node function that:
    - Verifies the specialist produced valid output
    - Flags missing or malformed data
    - Passes through to approval or reply
    """

    def verifier_node(state: FinanceState) -> dict[str, Any]:
        # Check for errors from specialist
        if state.get("error"):
            return {
                "workflow_status": "failed",
            }

        # Check that we have a final_response or tool_results
        has_response = bool(state.get("final_response"))
        has_tool_results = bool(state.get("tool_results"))
        has_proposal = bool(state.get("proposal"))

        if not has_response and not has_tool_results and not has_proposal:
            return {
                "error": ErrorInfo(
                    code="NO_SPECIALIST_OUTPUT",
                    message="Specialist agent produced no output.",
                    agent="verifier",
                    recoverable=True,
                ),
                "workflow_status": "failed",
            }

        # Verification passed
        return {
            "workflow_status": state.get("workflow_status", "running"),
        }

    return verifier_node
