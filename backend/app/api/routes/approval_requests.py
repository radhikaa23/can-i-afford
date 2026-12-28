from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, get_current_user
from app.database.connection import get_db
from app.models.approval_request import ApprovalRequest
from app.models.conversation import Conversation
from app.schemas.approval_request import (
    ApprovalRequestCreate,
    ApprovalRequestRead,
    ApprovalRequestResolve,
)


router = APIRouter(prefix="/approval-requests", tags=["approval requests"])


@router.get("", response_model=list[ApprovalRequestRead])
def list_approval_requests(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
):
    return (
        db.query(ApprovalRequest)
        .filter(ApprovalRequest.user_id == current_user["id"])
        .order_by(ApprovalRequest.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


@router.post("", response_model=ApprovalRequestRead, status_code=201)
def create_approval_request(
    payload: ApprovalRequestCreate,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.conversation_id is not None:
        conversation = (
            db.query(Conversation)
            .filter(
                Conversation.id == payload.conversation_id,
                Conversation.user_id == current_user["id"],
            )
            .first()
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")

    approval_request = ApprovalRequest(
        user_id=current_user["id"],
        conversation_id=payload.conversation_id,
        action_type=payload.action_type,
        proposal_data=payload.proposal_data,
    )
    db.add(approval_request)
    db.commit()
    db.refresh(approval_request)
    return approval_request


def _get_owned_request(db: Session, request_id: UUID, user_id: UUID) -> ApprovalRequest:
    approval_request = (
        db.query(ApprovalRequest)
        .filter(ApprovalRequest.id == request_id, ApprovalRequest.user_id == user_id)
        .first()
    )
    if approval_request is None:
        raise HTTPException(status_code=404, detail="Approval request not found.")
    return approval_request


@router.get("/{request_id}", response_model=ApprovalRequestRead)
def get_approval_request(
    request_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _get_owned_request(db, request_id, current_user["id"])


@router.patch("/{request_id}", response_model=ApprovalRequestRead)
def resolve_approval_request(
    request_id: UUID,
    payload: ApprovalRequestResolve,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    approval_request = _get_owned_request(db, request_id, current_user["id"])
    if approval_request.status != "pending":
        raise HTTPException(status_code=409, detail="Approval request is already resolved.")
    approval_request.status = payload.status
    approval_request.resolved_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(approval_request)
    return approval_request
