from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import Field

from app.schemas.common import ORMModel


class ApprovalRequestCreate(ORMModel):
    conversation_id: UUID | None = None
    action_type: str = Field(min_length=1, max_length=100)
    proposal_data: dict[str, Any] = Field(min_length=1)


class ApprovalRequestResolve(ORMModel):
    status: Literal["approved", "rejected"]


class ApprovalRequestRead(ORMModel):
    id: UUID
    conversation_id: UUID | None
    action_type: str
    proposal_data: dict[str, Any]
    status: str
    created_at: datetime
    resolved_at: datetime | None
