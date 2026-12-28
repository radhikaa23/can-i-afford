from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, get_current_user
from app.database.connection import get_db
from app.models.conversation import Conversation
from app.models.message import Message
from app.schemas.chat import ChatRequest
from app.services.agent_runtime import create_agent_service
from app.services.agent_service import AgentServiceResponse
from app.services.approval_persistence import (
    execute_approved,
    find_handoff_approval,
    get_pending_approval,
    record_pending_proposal,
    reject_pending_approval,
)


router = APIRouter(prefix="/api/chat", tags=["AI assistant"])


@router.get("/{conversation_id}/pending", response_model=AgentServiceResponse)
def pending_approval(
    conversation_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Reload a pending approval after navigation or a frontend refresh."""
    conversation = (
        db.query(Conversation)
        .filter(Conversation.id == conversation_id, Conversation.user_id == current_user["id"])
        .one_or_none()
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    row = get_pending_approval(db, user_id=current_user["id"], conversation_id=conversation.id)
    if row is None:
        raise HTTPException(status_code=404, detail="No pending approval was found.")
    return {
        "conversation_id": str(conversation.id),
        "user_id": str(current_user["id"]),
        "final_response": "Review the saved proposal, then approve or reject it.",
        "workflow_status": "waiting_for_approval",
        "proposal": {
            "proposal_id": row.idempotency_key,
            "action_type": row.action_type,
            "title": f"Proposed action: {row.action_type.replace('_', ' ')}",
            "proposal_data": row.proposal_data,
        },
        "pending_question": None,
        "save_handoff": None,
        "dashboard_events": [],
        "error": None,
        "requires_approval": True,
        "requires_clarification": False,
        "persistence_status": "pending",
        "persisted_action": None,
        "pending_approval_id": str(row.id),
    }


@router.post("", response_model=AgentServiceResponse)
def chat(
    payload: ChatRequest,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conversation = (
        db.query(Conversation)
        .filter(
            Conversation.id == payload.conversation_id,
            Conversation.user_id == current_user["id"],
        )
        .one_or_none()
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    clean_message = payload.message.strip()
    if not clean_message:
        raise HTTPException(status_code=422, detail="message must not be empty.")

    db.add(Message(
        conversation_id=conversation.id,
        user_id=current_user["id"],
        role="user",
        content=clean_message,
    ))
    conversation.updated_at = datetime.now(timezone.utc)
    db.commit()

    # Database approval rows allow the decision to complete safely even if the
    # in-memory LangGraph checkpointer was restarted between proposal and click.
    exact_decision = clean_message.lower()
    if exact_decision in {"approve", "approved", "confirm", "proceed"}:
        row = get_pending_approval(db, user_id=current_user["id"], conversation_id=conversation.id)
        if row is not None:
            service = create_agent_service(db, current_user["id"])
            checkpoint = service.get_workflow_state(str(current_user["id"]), str(conversation.id))
            response = (
                service.handle_message(
                    user_id=str(current_user["id"]),
                    conversation_id=str(conversation.id),
                    message=clean_message,
                )
                if checkpoint.get("workflow_status") == "waiting_for_approval"
                else None
            )
            if response is None or response.save_handoff is None:
                result, event = execute_approved(
                    db,
                    row,
                    user_id=current_user["id"],
                    conversation_id=conversation.id,
                )
                response = AgentServiceResponse(
                    conversation_id=str(conversation.id),
                    user_id=str(current_user["id"]),
                    final_response=f"Approved and saved your {result['entity']}.",
                    workflow_status="completed",
                    requires_approval=False,
                    persistence_status="persisted",
                    persisted_action=result,
                    dashboard_events=[event] if event else [],
                )
        else:
            response = create_agent_service(db, current_user["id"]).handle_message(
                user_id=str(current_user["id"]), conversation_id=str(conversation.id), message=clean_message
            )
    elif exact_decision in {"reject", "rejected", "cancel", "decline"}:
        row = get_pending_approval(db, user_id=current_user["id"], conversation_id=conversation.id)
        if row is not None:
            service = create_agent_service(db, current_user["id"])
            checkpoint = service.get_workflow_state(str(current_user["id"]), str(conversation.id))
            if checkpoint.get("workflow_status") == "waiting_for_approval":
                # Keep the shared LangGraph checkpoint in sync with the durable
                # approval row; no persistence handoff is produced for reject.
                service.handle_message(
                    user_id=str(current_user["id"]),
                    conversation_id=str(conversation.id),
                    message=clean_message,
                )
            reject_pending_approval(row)
            response = AgentServiceResponse(
                conversation_id=str(conversation.id),
                user_id=str(current_user["id"]),
                final_response="Rejected. No financial record was changed.",
                workflow_status="completed",
                persistence_status="rejected",
            )
        else:
            response = create_agent_service(db, current_user["id"]).handle_message(
                user_id=str(current_user["id"]), conversation_id=str(conversation.id), message=clean_message
            )
    else:
        response = create_agent_service(db, current_user["id"]).handle_message(
            user_id=str(current_user["id"]),
            conversation_id=str(conversation.id),
            message=clean_message,
        )

    if response.requires_approval and response.proposal:
        row = record_pending_proposal(
            db,
            user_id=current_user["id"],
            conversation_id=conversation.id,
            proposal=response.proposal,
        )
        response.pending_approval_id = str(row.id)
        response.persistence_status = "pending"

    if response.save_handoff:
        handoff = response.save_handoff
        action_type = handoff.get("action_type")
        proposal_data = handoff.get("data")
        if not isinstance(action_type, str) or not isinstance(proposal_data, dict):
            raise HTTPException(status_code=502, detail="Agent returned an invalid approved action.")
        row = find_handoff_approval(
            db,
            user_id=current_user["id"],
            conversation_id=conversation.id,
            action_type=action_type,
            proposal_data=proposal_data,
        )
        if row is None:
            raise HTTPException(status_code=409, detail="No matching immutable approval proposal was found.")
        result, event = execute_approved(
            db,
            row,
            user_id=current_user["id"],
            conversation_id=conversation.id,
            handoff=handoff,
        )
        response.persistence_status = "persisted"
        response.persisted_action = result
        response.dashboard_events = [event] if event else []
        response.final_response = f"Approved and saved your {result['entity']}."

    if response.final_response:
        db.add(Message(
            conversation_id=conversation.id,
            user_id=current_user["id"],
            role="assistant",
            content=response.final_response,
        ))
    conversation.updated_at = datetime.now(timezone.utc)
    db.commit()
    return response
