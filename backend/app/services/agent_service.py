"""
Centralized AgentService for TaskPilot Finance AI.

Acts as the single bridge between the FastAPI backend and the LangGraph
multi-agent finance system. Handles:
- Authenticated user/conversation validation and cross-user isolation.
- Financial profile retrieval via injected FinancialRepository.
- FinanceState initialization and checkpointed conversation continuity.
- Approval and clarification resumption via app.graph.resume helpers.
- Structured, JSON-serializable response DTOs including save_handoff
  and dashboard_events (without performing any database writes).

No PostgreSQL, SQLAlchemy, FastAPI, or concrete repository imports here.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from langchain_core.messages import HumanMessage
from pydantic import BaseModel, Field

from app.agents.coordinator import create_coordinator_node
from app.agents.goal_planner import create_goal_planner_node
from app.agents.purchase_advisor import create_purchase_advisor_node
from app.agents.spending_watch import create_spending_watch_node
from app.graph.builder import build_graph
from app.graph.checkpoint import create_checkpoint_config, get_checkpointer
from app.graph.resume import (
    get_graph_state,
    is_paused_for_approval,
    is_paused_for_clarification,
    resume_after_approval,
    resume_after_clarification,
)
from app.tools import FinancialRepository, build_agent_tools
from app.tools._common import serialize_value


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

VALID_WORKFLOW_STATUSES = {
    "running",
    "waiting_for_clarification",
    "waiting_for_approval",
    "completed",
    "failed",
}


# ---------------------------------------------------------------------------
# Structured Response DTO
# ---------------------------------------------------------------------------

class AgentServiceResponse(BaseModel):
    """JSON-serializable response returned by AgentService.handle_message()."""

    conversation_id: str
    user_id: str
    final_response: Optional[str] = None
    workflow_status: str = "completed"
    proposal: Optional[Dict[str, Any]] = None
    pending_question: Optional[str] = None
    save_handoff: Optional[Dict[str, Any]] = None
    dashboard_events: List[Dict[str, Any]] = Field(default_factory=list)
    error: Optional[Dict[str, Any]] = None
    requires_approval: bool = False
    requires_clarification: bool = False
    persistence_status: str | None = None
    persisted_action: Dict[str, Any] | None = None
    pending_approval_id: str | None = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _make_error(
    code: str,
    message: str,
    *,
    recoverable: bool = True,
) -> Dict[str, Any]:
    return {
        "code": code,
        "message": message,
        "agent": "coordinator",
        "occurred_at": _now_iso(),
        "recoverable": recoverable,
    }


def _validate_non_empty(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string.")
    return value.strip()


# ---------------------------------------------------------------------------
# AgentService
# ---------------------------------------------------------------------------

class AgentService:
    """Single entry point connecting the backend to the multi-agent graph.

    All repository access is injected through `FinancialRepository`.
    Database persistence, authentication, and dashboard publishing remain
    the backend's responsibility.
    """

    def __init__(
        self,
        repository: FinancialRepository,
        checkpointer: Optional[object] = None,
        graph_factory: Optional[Callable[[str], Any]] = None,
    ) -> None:
        """Initialize AgentService.

        Args:
            repository: Injected concrete FinancialRepository implementation.
            checkpointer: Optional LangGraph checkpointer (e.g. PostgresSaver).
                Defaults to an in-memory MemorySaver via get_checkpointer().
            graph_factory: Optional callable `(user_id) -> compiled_graph`
                for testing or custom graph assembly. When omitted, builds
                the default multi-agent StateGraph bound to `user_id` and
                sharing `self._checkpointer`.
        """
        if repository is None:
            raise ValueError("repository is required.")
        self._repository = repository
        self._checkpointer = (
            checkpointer if checkpointer is not None else get_checkpointer()
        )
        self._graph_factory = graph_factory

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def handle_message(
        self,
        user_id: str,
        conversation_id: str,
        message: str,
    ) -> AgentServiceResponse:
        """Process a user message through the multi-agent LangGraph workflow.

        Handles four scenarios transparently:
        - A. New conversation (no checkpoint exists).
        - B. Existing conversation paused for approval.
        - C. Existing conversation paused for clarification.
        - D. Existing conversation without pending approval/clarification.
        """
        try:
            bound_user_id = _validate_non_empty(user_id, "user_id")
            thread_id = _validate_non_empty(conversation_id, "conversation_id")
            cleaned_message = _validate_non_empty(message, "message")
        except ValueError as exc:
            return self._error_response(
                user_id=user_id if isinstance(user_id, str) else "",
                conversation_id=conversation_id if isinstance(conversation_id, str) else "",
                code="INVALID_INPUT",
                message=str(exc),
                final_response=f"Invalid request: {exc}",
            )

        try:
            graph = self._get_graph(bound_user_id)
        except Exception as exc:  # noqa: BLE001
            return self._error_response(
                user_id=bound_user_id,
                conversation_id=thread_id,
                code="GRAPH_INIT_FAILED",
                message=str(exc),
                final_response="Unable to initialize the finance assistant workflow.",
            )

        # Inspect existing checkpoint state for this conversation thread
        existing_state = get_graph_state(graph, thread_id)

        # Safeguard: prevent cross-user access to another user's thread
        if existing_state and existing_state.get("user_id"):
            owner_id = existing_state.get("user_id")
            if owner_id != bound_user_id:
                return self._error_response(
                    user_id=bound_user_id,
                    conversation_id=thread_id,
                    code="CONVERSATION_ACCESS_DENIED",
                    message="Conversation belongs to a different user.",
                    final_response="You do not have access to this conversation.",
                    recoverable=False,
                )

        # Route according to current checkpoint state
        if existing_state:
            status = existing_state.get("workflow_status")
            if status is not None and status not in VALID_WORKFLOW_STATUSES:
                return self._error_response(
                    user_id=bound_user_id,
                    conversation_id=thread_id,
                    code="INVALID_WORKFLOW_STATE",
                    message=f"Unexpected workflow_status in checkpoint: {status!r}",
                    final_response="Conversation state is invalid. Please start a new conversation.",
                )

            if is_paused_for_approval(graph, thread_id):
                return self._handle_approval_resume(
                    graph, bound_user_id, thread_id, cleaned_message
                )

            if is_paused_for_clarification(graph, thread_id):
                return self._handle_clarification_resume(
                    graph, bound_user_id, thread_id, cleaned_message
                )

            return self._handle_existing_conversation(
                graph, bound_user_id, thread_id, cleaned_message
            )

        return self._handle_new_conversation(
            graph, bound_user_id, thread_id, cleaned_message
        )

    def get_workflow_state(self, user_id: str, conversation_id: str) -> Dict[str, Any]:
        """Return checkpointed workflow state only when its owner matches."""
        try:
            graph = self._get_graph(_validate_non_empty(user_id, "user_id"))
            thread_id = _validate_non_empty(conversation_id, "conversation_id")
            state = get_graph_state(graph, thread_id)
            if state and state.get("user_id") not in (None, user_id):
                return {}
            return state
        except Exception:  # noqa: BLE001
            return {}

    # ------------------------------------------------------------------
    # Graph construction
    # ------------------------------------------------------------------

    def _get_graph(self, user_id: str) -> Any:
        """Build a compiled LangGraph bound to the authenticated user_id."""
        if self._graph_factory is not None:
            return self._graph_factory(user_id)

        coordinator_tools = build_agent_tools("coordinator", self._repository, user_id)
        goal_tools = build_agent_tools("goal_planner", self._repository, user_id)
        purchase_tools = build_agent_tools("purchase_advisor", self._repository, user_id)
        spending_tools = build_agent_tools("spending_watch", self._repository, user_id)

        return build_graph(
            coordinator_node=create_coordinator_node(coordinator_tools),
            goal_planner_node=create_goal_planner_node(goal_tools),
            purchase_advisor_node=create_purchase_advisor_node(purchase_tools),
            spending_watch_node=create_spending_watch_node(spending_tools),
            checkpointer=self._checkpointer,
        )

    # ------------------------------------------------------------------
    # Context & state preparation
    # ------------------------------------------------------------------

    def _load_profile(self, user_id: str) -> tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
        """Fetch the user's financial profile from the injected repository.

        Returns `(profile, error_dict)`. Missing profiles are allowed and
        return `(None, None)`; repository exceptions return `(None, error)`.
        """
        try:
            profile = self._repository.get_profile(user_id)
            if profile is None:
                return None, None
            if not isinstance(profile, dict):
                return None, _make_error(
                    "INVALID_PROFILE_DATA",
                    "Repository returned a non-dict profile.",
                )
            return serialize_value(profile), None
        except Exception as exc:  # noqa: BLE001
            return None, _make_error(
                "REPOSITORY_ERROR",
                f"Failed to retrieve user profile: {exc}",
            )

    def _build_initial_state(
        self,
        user_id: str,
        conversation_id: str,
        message: str,
        profile: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Build the initial FinanceState payload for a new conversation."""
        state: Dict[str, Any] = {
            "user_id": user_id,
            "conversation_id": conversation_id,
            "messages": [HumanMessage(content=message)],
            "workflow_status": "running",
            "updated_at": _now_iso(),
        }
        if profile is not None:
            state["profile"] = profile
        return state

    def _build_continuation_state(
        self,
        user_id: str,
        conversation_id: str,
        message: str,
        profile: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Build state update for a follow-up turn in an idle conversation.

        Resets per-turn transient workflow fields so stale proposals,
        approvals, handoffs, or errors are never accidentally reused.
        Only the new HumanMessage is supplied because `messages` uses
        the `add_messages` reducer.
        """
        state: Dict[str, Any] = {
            "user_id": user_id,
            "conversation_id": conversation_id,
            "messages": [HumanMessage(content=message)],
            "workflow_status": "running",
            "proposal": None,
            "approval": None,
            "pending_question": None,
            "save_handoff": None,
            "dashboard_updates": [],
            "dashboard_events": [],
            "error": None,
            "final_response": None,
            "updated_at": _now_iso(),
        }
        if profile is not None:
            state["profile"] = profile
        return state

    # ------------------------------------------------------------------
    # Scenario handlers
    # ------------------------------------------------------------------

    def _handle_new_conversation(
        self,
        graph: Any,
        user_id: str,
        conversation_id: str,
        message: str,
    ) -> AgentServiceResponse:
        profile, repo_error = self._load_profile(user_id)
        if repo_error is not None:
            return AgentServiceResponse(
                conversation_id=conversation_id,
                user_id=user_id,
                workflow_status="failed",
                final_response=f"Error: {repo_error['message']}",
                error=repo_error,
            )

        initial_state = self._build_initial_state(
            user_id, conversation_id, message, profile
        )
        config = create_checkpoint_config(conversation_id)
        return self._invoke_graph(graph, initial_state, config, user_id, conversation_id)

    def _handle_existing_conversation(
        self,
        graph: Any,
        user_id: str,
        conversation_id: str,
        message: str,
    ) -> AgentServiceResponse:
        profile, repo_error = self._load_profile(user_id)
        if repo_error is not None:
            return AgentServiceResponse(
                conversation_id=conversation_id,
                user_id=user_id,
                workflow_status="failed",
                final_response=f"Error: {repo_error['message']}",
                error=repo_error,
            )

        turn_state = self._build_continuation_state(
            user_id, conversation_id, message, profile
        )
        config = create_checkpoint_config(conversation_id)
        return self._invoke_graph(graph, turn_state, config, user_id, conversation_id)

    def _handle_approval_resume(
        self,
        graph: Any,
        user_id: str,
        conversation_id: str,
        message: str,
    ) -> AgentServiceResponse:
        try:
            result = resume_after_approval(graph, conversation_id, message)
        except Exception as exc:  # noqa: BLE001
            return self._error_response(
                user_id=user_id,
                conversation_id=conversation_id,
                code="APPROVAL_RESUME_FAILED",
                message=str(exc),
                final_response="Failed to process your approval decision.",
            )
        return self._build_response(user_id, conversation_id, result)

    def _handle_clarification_resume(
        self,
        graph: Any,
        user_id: str,
        conversation_id: str,
        message: str,
    ) -> AgentServiceResponse:
        try:
            result = resume_after_clarification(graph, conversation_id, message)
        except Exception as exc:  # noqa: BLE001
            return self._error_response(
                user_id=user_id,
                conversation_id=conversation_id,
                code="CLARIFICATION_RESUME_FAILED",
                message=str(exc),
                final_response="Failed to continue the conversation with your answer.",
            )
        return self._build_response(user_id, conversation_id, result)

    def _invoke_graph(
        self,
        graph: Any,
        state_input: Dict[str, Any],
        config: Dict[str, Any],
        user_id: str,
        conversation_id: str,
    ) -> AgentServiceResponse:
        try:
            result = graph.invoke(state_input, config=config)
        except Exception as exc:  # noqa: BLE001
            return self._error_response(
                user_id=user_id,
                conversation_id=conversation_id,
                code="GRAPH_EXECUTION_FAILED",
                message=str(exc),
                final_response="An error occurred while processing your request.",
            )
        return self._build_response(user_id, conversation_id, result)

    # ------------------------------------------------------------------
    # Response formatting
    # ------------------------------------------------------------------

    def _build_response(
        self,
        user_id: str,
        conversation_id: str,
        raw_state: Any,
    ) -> AgentServiceResponse:
        if not isinstance(raw_state, dict):
            return self._error_response(
                user_id=user_id,
                conversation_id=conversation_id,
                code="INVALID_GRAPH_RESULT",
                message=f"Expected dict from graph, got {type(raw_state).__name__}.",
                final_response="Received an unexpected response from the workflow.",
            )

        workflow_status = raw_state.get("workflow_status") or "completed"
        proposal = serialize_value(raw_state.get("proposal"))
        approval = raw_state.get("approval")
        pending_question = raw_state.get("pending_question")
        save_handoff = serialize_value(raw_state.get("save_handoff"))
        dashboard_events = serialize_value(raw_state.get("dashboard_events") or [])
        error = serialize_value(raw_state.get("error"))
        final_response = raw_state.get("final_response")

        if not isinstance(dashboard_events, list):
            dashboard_events = []

        # Defense in depth: rejected proposals must never carry a save handoff
        if isinstance(approval, dict) and approval.get("status") == "rejected":
            save_handoff = None
            dashboard_events = []

        requires_approval = workflow_status == "waiting_for_approval" and proposal is not None
        requires_clarification = (
            workflow_status == "waiting_for_clarification" and bool(pending_question)
        )

        # Provide a helpful default message if still paused for approval
        if requires_approval and not final_response and isinstance(proposal, dict):
            title = proposal.get("title", "proposed action")
            final_response = (
                f"Action proposed: {title}. Please reply 'approve' or 'reject'."
            )

        return AgentServiceResponse(
            conversation_id=conversation_id,
            user_id=user_id,
            final_response=final_response,
            workflow_status=workflow_status,
            proposal=proposal if isinstance(proposal, dict) else None,
            pending_question=pending_question,
            save_handoff=save_handoff if isinstance(save_handoff, dict) else None,
            dashboard_events=dashboard_events,
            error=error if isinstance(error, dict) else None,
            requires_approval=requires_approval,
            requires_clarification=requires_clarification,
        )

    def _error_response(
        self,
        *,
        user_id: str,
        conversation_id: str,
        code: str,
        message: str,
        final_response: str,
        recoverable: bool = True,
    ) -> AgentServiceResponse:
        return AgentServiceResponse(
            conversation_id=conversation_id,
            user_id=user_id,
            final_response=final_response,
            workflow_status="failed",
            error=_make_error(code, message, recoverable=recoverable),
        )
