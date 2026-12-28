"""Persist approved chat proposals exactly once and publish user-scoped events."""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.models.alert import Alert
from app.models.approval_request import ApprovalRequest
from app.models.expense import Expense
from app.models.goal import Goal
from app.schemas.expense import ExpenseCreate, ExpenseUpdate
from app.schemas.goal import GoalCreate


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def _key(user_id: UUID, conversation_id: UUID, action_type: str, proposal_data: dict[str, Any]) -> str:
    source = _canonical({
        "user_id": str(user_id),
        "conversation_id": str(conversation_id),
        "action_type": action_type,
        "proposal_data": proposal_data,
    })
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def record_pending_proposal(
    db: Session,
    *,
    user_id: UUID,
    conversation_id: UUID,
    proposal: dict[str, Any],
) -> ApprovalRequest:
    """Save a proposal snapshot once. Existing approved snapshots stay resolved."""
    action_type = proposal.get("action_type")
    proposal_data = proposal.get("proposal_data")
    if not isinstance(action_type, str) or not action_type or not isinstance(proposal_data, dict):
        raise HTTPException(status_code=502, detail="Agent returned an invalid approval proposal.")
    proposed_user = proposal_data.get("user_id")
    if proposed_user is not None and str(proposed_user) != str(user_id):
        raise HTTPException(status_code=403, detail="Proposal owner does not match the authenticated user.")

    idem_key = _key(user_id, conversation_id, action_type, proposal_data)
    row = db.query(ApprovalRequest).filter(ApprovalRequest.idempotency_key == idem_key).with_for_update().one_or_none()
    if row is None:
        row = ApprovalRequest(
            user_id=user_id,
            conversation_id=conversation_id,
            action_type=action_type,
            proposal_data=proposal_data,
            idempotency_key=idem_key,
            status="pending",
        )
        db.add(row)
        db.flush()
    return row


def get_pending_approval(db: Session, *, user_id: UUID, conversation_id: UUID) -> ApprovalRequest | None:
    return (
        db.query(ApprovalRequest)
        .filter(
            ApprovalRequest.user_id == user_id,
            ApprovalRequest.conversation_id == conversation_id,
            ApprovalRequest.status == "pending",
        )
        .order_by(ApprovalRequest.created_at.desc())
        .with_for_update()
        .first()
    )


def find_handoff_approval(
    db: Session,
    *,
    user_id: UUID,
    conversation_id: UUID,
    action_type: str,
    proposal_data: dict[str, Any],
) -> ApprovalRequest | None:
    return (
        db.query(ApprovalRequest)
        .filter(
            ApprovalRequest.user_id == user_id,
            ApprovalRequest.conversation_id == conversation_id,
            ApprovalRequest.idempotency_key == _key(user_id, conversation_id, action_type, proposal_data),
        )
        .with_for_update()
        .one_or_none()
    )


def reject_pending_approval(row: ApprovalRequest) -> None:
    row.status = "rejected"
    row.resolved_at = datetime.now(timezone.utc)


def _check_handoff(row: ApprovalRequest, *, user_id: UUID, conversation_id: UUID, handoff: dict[str, Any]) -> None:
    if str(handoff.get("user_id")) != str(user_id) or str(handoff.get("conversation_id")) != str(conversation_id):
        raise HTTPException(status_code=403, detail="Approved action owner or conversation did not match.")
    if handoff.get("action_type") != row.action_type or handoff.get("data") != row.proposal_data:
        raise HTTPException(status_code=409, detail="Approved proposal changed after review; action was not saved.")
    if row.idempotency_key != _key(user_id, conversation_id, row.action_type, row.proposal_data):
        raise HTTPException(status_code=409, detail="Approval fingerprint is invalid; action was not saved.")


def _current_expense(expense: Expense) -> dict[str, Any]:
    return {
        "id": str(expense.id),
        "user_id": str(expense.user_id),
        "transaction_type": expense.transaction_type,
        "amount": str(expense.amount),
        "category": expense.category,
        "description": expense.description,
        "transaction_date": expense.transaction_date.isoformat(),
        "created_at": expense.created_at.isoformat() if expense.created_at else None,
    }


def _execute(db: Session, row: ApprovalRequest, user_id: UUID) -> dict[str, Any]:
    data = row.proposal_data
    if row.action_type == "add_expense":
        clean = {key: value for key, value in data.items() if key != "user_id"}
        try:
            validated = ExpenseCreate.model_validate(clean)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail="Approved expense proposal is invalid.") from exc
        record = Expense(user_id=user_id, **validated.model_dump())
        db.add(record)
        db.flush()
        return {"entity": "expense", "action": "create", "id": str(record.id)}

    if row.action_type == "update_expense":
        if str(data.get("user_id")) != str(user_id):
            raise HTTPException(status_code=403, detail="Expense proposal owner did not match.")
        try:
            expense_id = UUID(str(data.get("expense_id")))
        except (ValueError, TypeError):
            raise HTTPException(status_code=422, detail="Approved expense ID is invalid.") from None
        record = (
            db.query(Expense)
            .filter(Expense.id == expense_id, Expense.user_id == user_id)
            .with_for_update()
            .one_or_none()
        )
        if record is None:
            raise HTTPException(status_code=404, detail="Expense was not found for this account.")
        expected = data.get("current")
        if not isinstance(expected, dict):
            raise HTTPException(status_code=409, detail="Approved expense snapshot is missing.")
        actual = _current_expense(record)
        for field in ("id", "user_id", "transaction_type", "amount", "category", "description", "transaction_date"):
            if str(expected.get(field)) != str(actual.get(field)):
                raise HTTPException(status_code=409, detail="Expense changed after proposal; request a fresh approval.")
        updates = data.get("updates")
        if not isinstance(updates, dict) or not updates:
            raise HTTPException(status_code=422, detail="Approved expense updates are invalid.")
        try:
            validated = ExpenseUpdate.model_validate(updates).model_dump(exclude_unset=True)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail="Approved expense updates are invalid.") from exc
        for field, value in validated.items():
            setattr(record, field, value)
        db.flush()
        return {"entity": "expense", "action": "update", "id": str(record.id)}

    if row.action_type == "create_goal":
        fields = {key: data[key] for key in ("title", "target_amount", "current_amount", "deadline", "status") if key in data}
        try:
            validated = GoalCreate.model_validate(fields)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail="Approved goal proposal is invalid.") from exc
        record = Goal(user_id=user_id, **validated.model_dump())
        db.add(record)
        db.flush()
        return {"entity": "goal", "action": "create", "id": str(record.id), "title": record.title}

    if row.action_type == "generate_purchase_plan":
        # No purchase_plans table exists in the agreed schema. Persist the
        # immutable approved plan alongside this approval's execution result.
        return {
            "entity": "purchase_plan",
            "action": "save",
            "id": str(row.id),
            "data": data,
        }

    raise HTTPException(status_code=422, detail=f"Approved action '{row.action_type}' has no supported database operation yet.")


def _persist_dashboard_event(db: Session, row: ApprovalRequest, result: dict[str, Any]) -> dict[str, Any]:
    event_key = hashlib.sha256(f"dashboard:{row.idempotency_key}".encode("utf-8")).hexdigest()
    existing = db.query(Alert).filter(Alert.event_key == event_key).one_or_none()
    entity = str(result["entity"])
    action = str(result["action"])
    if entity == "purchase_plan":
        title = "Purchase plan saved"
        item_name = result.get("data", {}).get("item_name", "your purchase")
        detail = f"Your approved plan for {item_name} is saved in this conversation."
    else:
        title = f"{entity.title()} {action}d" if action == "create" else f"{entity.title()} updated"
        detail = f"Your {entity} was {action}d and is available on your dashboard."
    if result.get("title"):
        detail = f"Your goal '{result['title']}' was added and is available on your dashboard."
    if existing is None:
        db.add(Alert(
            user_id=row.user_id,
            alert_type="agent_update",
            title=title,
            message=detail,
            event_key=event_key,
        ))
    return {
        "type": "dashboard_update",
        "action": action,
        "entity": entity,
        "data": {"id": result["id"]},
        "user_id": str(row.user_id),
        "conversation_id": str(row.conversation_id),
    }


def execute_approved(
    db: Session,
    row: ApprovalRequest,
    *,
    user_id: UUID,
    conversation_id: UUID,
    handoff: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Execute a pending snapshot once, atomically with result and alert."""
    if row.user_id != user_id or row.conversation_id != conversation_id:
        raise HTTPException(status_code=404, detail="Approval request not found.")
    if handoff is not None:
        _check_handoff(row, user_id=user_id, conversation_id=conversation_id, handoff=handoff)
    if row.status == "approved" and row.execution_result:
        return row.execution_result, None
    if row.status != "pending":
        raise HTTPException(status_code=409, detail="This approval request is no longer pending.")
    result = _execute(db, row, user_id)
    row.status = "approved"
    row.resolved_at = datetime.now(timezone.utc)
    row.execution_result = result
    event = _persist_dashboard_event(db, row, result)
    db.flush()
    return result, event


def pending_payload(row: ApprovalRequest) -> dict[str, Any]:
    return {
        "conversation_id": str(row.conversation_id),
        "user_id": str(row.user_id),
        "final_response": "Approval required. Review this saved proposal, then approve or reject it.",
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
