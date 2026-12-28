from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.schemas.common import ORMModel


class GoalCreate(ORMModel):
    title: str = Field(min_length=1, max_length=150)
    target_amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    current_amount: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=12, decimal_places=2)
    deadline: date | None = None
    status: Literal["active", "completed", "paused"] = "active"


class GoalUpdate(ORMModel):
    title: str | None = Field(default=None, min_length=1, max_length=150)
    target_amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    current_amount: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    deadline: date | None = None
    status: Literal["active", "completed", "paused"] | None = None


class GoalRead(GoalCreate):
    id: UUID
    created_at: datetime
