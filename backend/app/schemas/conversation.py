from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.schemas.common import ORMModel


class ConversationCreate(ORMModel):
    title: str | None = Field(default=None, max_length=200)


class ConversationUpdate(ORMModel):
    title: str | None = Field(default=None, max_length=200)
    status: Literal["active", "archived"] | None = None


class ConversationRead(ORMModel):
    id: UUID
    title: str | None
    status: str
    created_at: datetime
    updated_at: datetime
