"""
Approval node for TaskPilot Finance AI LangGraph.

Handles user approval/rejection of proposed financial actions.
Checks for explicit approval/rejection language in the latest user message
to avoid auto-approving when the user asks a new question.
"""

from __future__ import annotations

from typing import Any, Callable

from app.agents.state import (
    FinanceState,
    Approval,
    ApprovalStatus,
)


# Keywords that indicate explicit approval or rejection
APPROVAL_KEYWORDS = {"approve", "approved", "yes", "confirm", "okay", "ok", "proceed", "go ahead"}
REJECTION_KEYWORDS = {"reject", "rejected", "no", "cancel", "stop", "abort", "decline"}


def _now_iso() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _message_looks_like_approval(messages: list) -> bool:
    """Check if the latest user message looks like an explicit approval."""
    if not messages:
        return False
    latest = messages[-1]
    content = getattr(latest, "content", str(latest)).lower().strip()
    # Short messages are more likely to be approval responses
    words = content.split()
    if len(words) <= 3:
        return any(word in APPROVAL_KEYWORDS for word in words)
    return False


def _message_looks_like_rejection(messages: list) -> bool:
    """Check if the latest user message looks like an explicit rejection."""
    if not messages:
        return False
    latest = messages[-1]
    content = getattr(latest, "content", str(latest)).lower().strip()
    words = content.split()
    if len(words) <= 3:
        return any(word in REJECTION_KEYWORDS for word in words)
    return False


def create_approval_node() -> Callable[[FinanceState], dict[str, Any]]:
    """Create an approval node.

    The node:
    - If there's a pending proposal and the user message explicitly approves,
      sets approval status to "approved"
    - If the user message explicitly rejects, sets status to "rejected"
    - If there's a pending proposal but no clear approval/rejection,
      keeps status as "pending" (waiting for explicit user action)

    Returns a LangGraph node function.
    """

    def approval_node(state: FinanceState) -> dict[str, Any]:
        proposal = state.get("proposal")
        if not proposal:
            return {}

        messages = state.get("messages", [])
        existing_approval = state.get("approval")

        # If already resolved, don't change
        if existing_approval and existing_approval.get("status") in (
            "approved", "rejected", "expired"
        ):
            return {}

        # Check for explicit approval/rejection in latest user message
        if _message_looks_like_approval(messages):
            approval: Approval = {
                "approval_id": (
                    existing_approval.get("approval_id", "pending")
                    if existing_approval
                    else "pending"
                ),
                "user_id": state.get("user_id", ""),
                "conversation_id": state.get("conversation_id", ""),
                "action_type": proposal.get("action_type", ""),
                "proposal_data": proposal.get("proposal_data", {}),
                "status": "approved",  # type: ignore[assignment]
                "resolved_at": _now_iso(),
            }
            return {
                "approval": approval,
                "workflow_status": "running",
            }

        if _message_looks_like_rejection(messages):
            approval: Approval = {
                "approval_id": (
                    existing_approval.get("approval_id", "pending")
                    if existing_approval
                    else "pending"
                ),
                "user_id": state.get("user_id", ""),
                "conversation_id": state.get("conversation_id", ""),
                "action_type": proposal.get("action_type", ""),
                "proposal_data": proposal.get("proposal_data", {}),
                "status": "rejected",  # type: ignore[assignment]
                "resolved_at": _now_iso(),
            }
            return {
                "approval": approval,
                "workflow_status": "failed",
            }

        # No clear approval/rejection — keep waiting
        # Return current state unchanged so the service layer knows it's still pending
        return {
            "workflow_status": "waiting_for_approval",
        }

    return approval_node
