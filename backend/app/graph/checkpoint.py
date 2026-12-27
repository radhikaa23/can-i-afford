"""
Checkpointing for TaskPilot Finance AI LangGraph.

Provides checkpointer factories for conversation continuity.
MemorySaver for development; PostgresSaver can be swapped in by the
database teammate for production.
"""

from __future__ import annotations

from typing import Any, Optional

from langgraph.checkpoint.memory import MemorySaver


def get_checkpointer(use_postgres: bool = False) -> Optional[object]:
    """Return a checkpointer for LangGraph conversation continuity.

    Args:
        use_postgres: If True, return None so the teammate can inject
            a PostgresSaver later. Defaults to MemorySaver.

    Returns:
        A LangGraph checkpointer instance, or None for postgres.
    """
    if use_postgres:
        # Teammate will inject PostgresSaver here
        return None
    return MemorySaver()


def create_checkpoint_config(thread_id: str) -> dict[str, Any]:
    """Create a LangGraph invocation config for a given conversation thread.

    Args:
        thread_id: Unique conversation identifier (e.g. conversation_id).

    Returns:
        A dict suitable for passing as `config` to graph.invoke() or
        graph.update_state().
    """
    return {"configurable": {"thread_id": thread_id}}
