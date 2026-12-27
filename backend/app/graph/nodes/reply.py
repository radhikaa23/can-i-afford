"""
Reply node for TaskPilot Finance AI LangGraph.

Formats the final response to the user based on the workflow state.
Handles completed responses, clarification requests, approval requests,
and errors.
"""

from __future__ import annotations

from typing import Any, Callable

from app.agents.state import FinanceState


def create_reply_node() -> Callable[[FinanceState], dict[str, Any]]:
    """Create a reply node that formats the final user response.

    Returns a LangGraph node function that:
    - Extracts the final response from state
    - Formats clarification questions
    - Formats approval requests
    - Formats errors
    """

    def reply_node(state: FinanceState) -> dict[str, Any]:
        status = state.get("workflow_status", "running")
        final_response = state.get("final_response")
        error = state.get("error")
        proposal = state.get("proposal")
        approval = state.get("approval")
        pending_question = state.get("pending_question")

        # Build the response message
        if status == "waiting_for_clarification" and pending_question:
            response_text = pending_question
        elif approval and approval.get("status") == "rejected":
            title = proposal.get("title", "Proposed action") if proposal else "Proposed action"
            response_text = f"Action cancelled: '{title}' was rejected."
        elif error:
            response_text = f"Error: {error.get('message', 'Unknown error')}"
        elif final_response:
            response_text = final_response
        elif approval and approval.get("status") == "approved":
            title = proposal.get("title", "Proposed action") if proposal else "Proposed action"
            response_text = f"Action approved: '{title}' is ready to be saved."
        elif proposal:
            action_type = proposal.get("action_type", "")
            title = proposal.get("title", "")
            desc = proposal.get("description", "")
            response_text = (
                f"Action proposed: {title}\n{desc}\n"
                f"Please approve or reject this {action_type} action."
            )
        else:
            response_text = "I'm not sure how to help with that."

        return {
            "final_response": response_text,
            "workflow_status": status,
        }

    return reply_node
