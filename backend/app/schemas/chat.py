from uuid import UUID

from pydantic import Field

from app.schemas.common import ORMModel


class ChatRequest(ORMModel):
    conversation_id: UUID
    message: str = Field(min_length=1, max_length=4000)

