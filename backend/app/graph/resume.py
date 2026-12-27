"""
Checkpoint resumption for TaskPilot Finance AI LangGraph.

Handles resuming paused workflows after user approval or clarification.
Uses LangGraph checkpoints (MemorySaver by default) to maintain
conversation continuity across interruptions.
"""

from __future__ import annotations

from typing import Any




def get_graph_state(graph: Any, thread_id: str) -> dict[str, Any]:
    """Inspect the current checkpointed state for a conversation thread.

    Args:
        graph: A compiled LangGraph StateGraph.
        thread_id: Unique conversation identifier.

    Returns:
        The current state dict, or an empty dict if no checkpoint exists.
    """
    config = {"configurable": {"thread_id": thread_id}}
    try:
        state = graph.get_state(config)
        if state is None:
            return {}
        return state.values if hasattr(state, "values") else dict(state)
    except Exception:
        return {}


def is_paused_for_approval(graph: Any, thread_id: str) -> bool:
    """Check if the graph is paused waiting for user approval."""
    state = get_graph_state(graph, thread_id)
    return state.get("workflow_status") == "waiting_for_approval"


def is_paused_for_clarification(graph: Any, thread_id: str) -> bool:
    """Check if the graph is paused waiting for user clarification."""
    state = get_graph_state(graph, thread_id)
    return state.get("workflow_status") == "waiting_for_clarification"


def resume_after_approval(
    graph: Any,
    thread_id: str,
    decision: str,
) -> dict[str, Any]:
    """Resume a graph paused at waiting_for_approval with a user decision.

    The decision must be an explicit "approve" or "reject". Any other value
    (including a new question) leaves the graph paused unchanged.

    Args:
        graph: A compiled LangGraph StateGraph.
        thread_id: Unique conversation identifier.
        decision: "approve" or "reject".

    Returns:
        The resulting state after resuming, or the current paused state
        if the decision is not a clear approve/reject.
    """
    config = {"configurable": {"thread_id": thread_id}}
    current_state = get_graph_state(graph, thread_id)

    proposal = current_state.get("proposal")
    if not proposal:
        return current_state

    existing_approval = current_state.get("approval")
    if existing_approval and existing_approval.get("status") in (
        "approved", "rejected", "expired"
    ):
        return current_state

    decision_lower = decision.strip().lower()

    # Only explicit approve/reject resumes the workflow.
    # A new question or ambiguous input leaves the graph paused.
    if decision_lower in ("approve", "approved", "yes", "confirm", "ok", "proceed"):
        from datetime import datetime, timezone
        resolved_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        approval: dict[str, Any] = {
            "approval_id": (
                existing_approval.get("approval_id", "pending")
                if existing_approval
                else "pending"
            ),
            "user_id": current_state.get("user_id", ""),
            "conversation_id": current_state.get("conversation_id", ""),
            "action_type": proposal.get("action_type", ""),
            "proposal_data": proposal.get("proposal_data", {}),
            "status": "approved",  # type: ignore[arg-type]
            "resolved_at": resolved_at,
        }

        # Update the checkpointed state as if emitted by the approval node
        # so LangGraph follows route_after_approval -> save -> watch/reply
        graph.update_state(
            config,
            {
                "approval": approval,
                "workflow_status": "running",
            },
            as_node="approval",
        )

        # Re-invoke the graph from the checkpoint to execute save -> watch/reply
        result = graph.invoke(None, config=config)
        return result if isinstance(result, dict) else {}

    if decision_lower in ("reject", "rejected", "no", "cancel", "stop", "abort", "decline"):
        from datetime import datetime, timezone
        resolved_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        approval: dict[str, Any] = {
            "approval_id": (
                existing_approval.get("approval_id", "pending")
                if existing_approval
                else "pending"
            ),
            "user_id": current_state.get("user_id", ""),
            "conversation_id": current_state.get("conversation_id", ""),
            "action_type": proposal.get("action_type", ""),
            "proposal_data": proposal.get("proposal_data", {}),
            "status": "rejected",  # type: ignore[arg-type]
            "resolved_at": resolved_at,
        }

        graph.update_state(
            config,
            {
                "approval": approval,
                "workflow_status": "failed",
            },
            as_node="approval",
        )

        result = graph.invoke(None, config=config)
        return result if isinstance(result, dict) else {}

    # Not a clear approve/reject — leave the graph paused
    return current_state


def resume_after_clarification(
    graph: Any,
    thread_id: str,
    answer: str,
) -> dict[str, Any]:
    """Resume a graph paused at waiting_for_clarification with a user answer.

    The user's answer is injected as a new human message and the graph is
    re-invoked from the checkpoint so the coordinator can re-classify.

    Args:
        graph: A compiled LangGraph StateGraph.
        thread_id: Unique conversation identifier.
        answer: The user's clarification response.

    Returns:
        The resulting state after resuming, or the current paused state
        if no clarification was pending.
    """
    config = {"configurable": {"thread_id": thread_id}}
    current_state = get_graph_state(graph, thread_id)

    if current_state.get("workflow_status") != "waiting_for_clarification":
        return current_state

    # Inject only the new user message (add_messages reducer appends it)
    from langchain_core.messages import HumanMessage

    result = graph.invoke(
        {
            "messages": [HumanMessage(content=answer)],
            "workflow_status": "running",
            "pending_question": None,
        },
        config=config,
    )
    return result if isinstance(result, dict) else {}
