"""
Save handoff node for TaskPilot Finance AI LangGraph.

Prepares structured data for the database teammate to persist.
Does not write to the database itself — prepares save_handoff and
dashboard_updates for the FastAPI layer.
"""

from __future__ import annotations

from typing import Any, Callable

from app.agents.state import FinanceState


def create_save_node() -> Callable[[FinanceState], dict[str, Any]]:
    """Create a save handoff node.

    The node:
    - Reads approved proposals from state
    - Prepares save_handoff with entity type and data
    - Prepares dashboard_updates for the frontend
    - Does NOT write to the database (teammate's responsibility)

    Returns a LangGraph node function.
    """

    def save_node(state: FinanceState) -> dict[str, Any]:
        proposal = state.get("proposal")
        approval = state.get("approval")

        if not proposal or not approval:
            return {}

        approval_status = approval.get("status")
        if approval_status != "approved":
            return {}

        action_type = proposal.get("action_type", "")
        proposal_data = proposal.get("proposal_data", {})

        # Build save_handoff for the database teammate
        save_handoff: dict[str, Any] = {
            "action_type": action_type,
            "proposal_id": proposal.get("proposal_id") or approval.get("approval_id", ""),
            "user_id": state.get("user_id", ""),
            "conversation_id": state.get("conversation_id", ""),
            "data": proposal_data,
            "approved_at": approval.get("resolved_at", ""),
        }

        # Build dashboard_updates based on action type
        dashboard_updates: list[dict[str, Any]] = []

        if action_type == "create_goal":
            dashboard_updates.append({
                "action": "create",
                "entity": "goal",
                "data": {
                    "title": proposal_data.get("title", ""),
                    "target_amount": proposal_data.get("target_amount", ""),
                    "current_amount": proposal_data.get("current_amount", "0"),
                    "deadline": proposal_data.get("deadline", ""),
                    "monthly_savings": proposal_data.get("available_monthly_savings", ""),
                    "status": "active",
                },
            })
        elif action_type == "generate_purchase_plan":
            dashboard_updates.append({
                "action": "create",
                "entity": "purchase_plan",
                "data": {
                    "item_name": proposal_data.get("item_name", ""),
                    "purchase_price": proposal_data.get("purchase_price", ""),
                    "down_payment": proposal_data.get("down_payment", ""),
                    "loan_amount": proposal_data.get("loan_amount", ""),
                    "monthly_emi": proposal_data.get("monthly_emi", ""),
                    "tenure_months": proposal_data.get("tenure_months", ""),
                    "payment_mode": proposal_data.get("payment_mode", ""),
                },
            })
        elif action_type == "add_expense":
            dashboard_updates.append({
                "action": "create",
                "entity": "expense",
                "data": {
                    "amount": proposal_data.get("amount", ""),
                    "category": proposal_data.get("category", ""),
                    "description": proposal_data.get("description", ""),
                    "transaction_type": proposal_data.get("transaction_type", "expense"),
                    "transaction_date": proposal_data.get("transaction_date", ""),
                },
            })
        elif action_type == "update_expense":
            dashboard_updates.append({
                "action": "update",
                "entity": "expense",
                "data": proposal_data,
            })

        return {
            "save_handoff": save_handoff,
            "dashboard_updates": dashboard_updates,
            "workflow_status": "running",
        }

    return save_node
