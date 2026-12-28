from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.schemas.common import ORMModel


class MessageCreate(ORMModel):
    content: str = Field(min_length=1)
    role: Literal["user"] = "user"


class MessageRead(ORMModel):
    id: UUID
    conversation_id: UUID
    role: str
    content: str
    created_at: datetime
