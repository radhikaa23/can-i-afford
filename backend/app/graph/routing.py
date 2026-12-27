"""
Conditional routing for TaskPilot Finance AI LangGraph.

Routes from Coordinator to specialist agents, and handles
verification, approval, save, and reply transitions.
"""

from __future__ import annotations

from typing import Literal

from app.agents.state import FinanceState, WorkflowStatus


def route_after_coordinator(state: FinanceState) -> Literal[
    "goal_planner", "purchase_advisor", "spending_watch", "reply", "end"
]:
    """Route from Coordinator based on active_agent and workflow_status."""
    status = state.get("workflow_status")
    active_agent = state.get("active_agent")

    # If clarification is needed, reply to user with the question
    if status == "waiting_for_clarification":
        return "reply"

    # Route to the specialist agent named by the coordinator
    if active_agent == "goal_planner":
        return "goal_planner"
    if active_agent == "purchase_advisor":
        return "purchase_advisor"
    if active_agent == "spending_watch":
        return "spending_watch"

    # Default: general response
    return "reply"


def route_after_specialist(state: FinanceState) -> Literal[
    "verifier", "reply"
]:
    """Route from specialist agent to verifier or reply."""
    status = state.get("workflow_status")

    # If failed, go to reply with error
    if status == "failed":
        return "reply"

    # Otherwise verify the result
    return "verifier"


def route_after_verifier(state: FinanceState) -> Literal[
    "approval", "save", "reply"
]:
    """Route from verifier based on approval requirement."""
    status = state.get("workflow_status")
    proposal = state.get("proposal")

    # If there's a proposal awaiting approval, go to approval node
    if status == "waiting_for_approval" and proposal is not None:
        return "approval"

    # If there's a save handoff, go to save
    if status == "running" and state.get("save_handoff"):
        return "save"

    # Otherwise reply
    return "reply"


def route_after_approval(state: FinanceState) -> Literal[
    "save", "reply"
]:
    """Route from approval node based on approval decision."""
    approval = state.get("approval")
    if approval is None:
        return "reply"

    approval_status = approval.get("status")
    if approval_status == "approved":
        return "save"
    # rejected, expired, or pending -> reply
    return "reply"


def route_after_save(state: FinanceState) -> Literal[
    "watch", "reply"
]:
    """Route from save node to watch for dashboard updates or reply."""
    if state.get("dashboard_updates"):
        return "watch"
    return "reply"


def is_waiting_for_approval(state: FinanceState) -> bool:
    """Check if the graph is paused waiting for user approval."""
    return state.get("workflow_status") == "waiting_for_approval"


def is_waiting_for_clarification(state: FinanceState) -> bool:
    """Check if the graph is paused waiting for user clarification."""
    return state.get("workflow_status") == "waiting_for_clarification"
