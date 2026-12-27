"""
Watch node for TaskPilot Finance AI LangGraph.

Readies dashboard update events for the FastAPI layer to publish.
After saving approved actions, this node ensures the dashboard
update events are formatted and ready for the frontend.
"""

from __future__ import annotations

from typing import Any, Callable

from app.agents.state import FinanceState


def create_watch_node() -> Callable[[FinanceState], dict[str, Any]]:
    """Create a watch node that prepares dashboard update events.

    The node:
    - Reads dashboard_updates from state (prepared by save node)
    - Formats them for the FastAPI layer to publish
    - Does not publish directly (teammate's responsibility)

    Returns a LangGraph node function.
    """

    def watch_node(state: FinanceState) -> dict[str, Any]:
        dashboard_updates = state.get("dashboard_updates", [])

        # Format dashboard events for the frontend
        events: list[dict[str, Any]] = []
        for update in dashboard_updates:
            events.append({
                "type": "dashboard_update",
                "action": update.get("action", ""),
                "entity": update.get("entity", ""),
                "data": update.get("data", {}),
                "user_id": state.get("user_id", ""),
                "conversation_id": state.get("conversation_id", ""),
            })

        return {
            "dashboard_events": events,
            "workflow_status": "completed",
        }

    return watch_node
