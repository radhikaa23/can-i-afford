"""Shared AgentService runtime dependencies for FastAPI requests."""

from functools import lru_cache
from uuid import UUID

from sqlalchemy.orm import Session

from app.graph.checkpoint import get_checkpointer
from app.repositories import SqlAlchemyFinancialRepository
from app.services.agent_service import AgentService


@lru_cache(maxsize=1)
def get_shared_checkpointer() -> object:
    """Return one in-memory checkpointer shared across requests in this process."""
    checkpointer = get_checkpointer()
    if checkpointer is None:
        raise RuntimeError("The configured LangGraph checkpointer is unavailable.")
    return checkpointer


def create_agent_service(db: Session, authenticated_user_id: UUID) -> AgentService:
    repository = SqlAlchemyFinancialRepository(db, authenticated_user_id)
    return AgentService(repository=repository, checkpointer=get_shared_checkpointer())

