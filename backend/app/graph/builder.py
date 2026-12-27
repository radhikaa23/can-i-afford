"""
LangGraph builder for TaskPilot Finance AI.

Assembles the four agent nodes plus shared workflow nodes into a
compiled StateGraph with conditional routing and checkpointer support.
"""

from __future__ import annotations

from typing import Any, Callable, Optional

from langgraph.graph import StateGraph, END

from app.agents.state import FinanceState
from app.graph.checkpoint import get_checkpointer
from app.graph.routing import (
    route_after_coordinator,
    route_after_specialist,
    route_after_verifier,
    route_after_approval,
    route_after_save,
)
from app.graph.nodes.verifier import create_verifier_node
from app.graph.nodes.approval import create_approval_node
from app.graph.nodes.reply import create_reply_node
from app.graph.nodes.save import create_save_node
from app.graph.nodes.watch import create_watch_node


def build_graph(
    coordinator_node: Callable[[FinanceState], dict],
    goal_planner_node: Callable[[FinanceState], dict],
    purchase_advisor_node: Callable[[FinanceState], dict],
    spending_watch_node: Callable[[FinanceState], dict],
    checkpointer: Optional[object] = None,
) -> Any:
    """Build and compile the Finance StateGraph.

    Args:
        coordinator_node: The coordinator LangGraph node.
        goal_planner_node: The goal planner LangGraph node.
        purchase_advisor_node: The purchase advisor LangGraph node.
        spending_watch_node: The spending watch LangGraph node.
        checkpointer: Optional checkpointer (MemorySaver by default).

    Returns:
        A compiled LangGraph StateGraph ready for invocation.
    """
    if checkpointer is None:
        checkpointer = get_checkpointer()

    builder = StateGraph(FinanceState)

    # Add agent nodes
    builder.add_node("coordinator", coordinator_node)
    builder.add_node("goal_planner", goal_planner_node)
    builder.add_node("purchase_advisor", purchase_advisor_node)
    builder.add_node("spending_watch", spending_watch_node)

    # Add shared workflow nodes
    builder.add_node("verifier", create_verifier_node())
    builder.add_node("approval", create_approval_node())
    builder.add_node("reply", create_reply_node())
    builder.add_node("save", create_save_node())
    builder.add_node("watch", create_watch_node())

    # Set entry point
    builder.set_entry_point("coordinator")

    # Conditional routing from coordinator to specialists
    builder.add_conditional_edges(
        "coordinator",
        route_after_coordinator,
        {
            "goal_planner": "goal_planner",
            "purchase_advisor": "purchase_advisor",
            "spending_watch": "spending_watch",
            "reply": "reply",
            "end": END,
        },
    )

    # Specialists route to verifier
    builder.add_conditional_edges(
        "goal_planner",
        route_after_specialist,
        {
            "verifier": "verifier",
            "reply": "reply",
        },
    )
    builder.add_conditional_edges(
        "purchase_advisor",
        route_after_specialist,
        {
            "verifier": "verifier",
            "reply": "reply",
        },
    )
    builder.add_conditional_edges(
        "spending_watch",
        route_after_specialist,
        {
            "verifier": "verifier",
            "reply": "reply",
        },
    )

    # Verifier routes to approval, save, or reply
    builder.add_conditional_edges(
        "verifier",
        route_after_verifier,
        {
            "approval": "approval",
            "save": "save",
            "reply": "reply",
        },
    )

    # Approval routes to save or reply
    builder.add_conditional_edges(
        "approval",
        route_after_approval,
        {
            "save": "save",
            "reply": "reply",
        },
    )

    # Save routes to watch or reply
    builder.add_conditional_edges(
        "save",
        route_after_save,
        {
            "watch": "watch",
            "reply": "reply",
        },
    )

    # Terminal nodes
    builder.add_edge("reply", END)
    builder.add_edge("watch", END)

    return builder.compile(checkpointer=checkpointer)


def build_default_graph(
    coordinator_node: Callable[[FinanceState], dict],
    goal_planner_node: Callable[[FinanceState], dict],
    purchase_advisor_node: Callable[[FinanceState], dict],
    spending_watch_node: Callable[[FinanceState], dict],
) -> Any:
    """Build the graph with default MemorySaver checkpointer."""
    return build_graph(
        coordinator_node=coordinator_node,
        goal_planner_node=goal_planner_node,
        purchase_advisor_node=purchase_advisor_node,
        spending_watch_node=spending_watch_node,
        checkpointer=get_checkpointer(),
    )
