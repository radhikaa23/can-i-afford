from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.schemas.common import ORMModel


class ExpenseFields(ORMModel):
    transaction_type: Literal["income", "expense"]
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    category: str = Field(min_length=1, max_length=100)
    description: str | None = None
    transaction_date: date


class ExpenseCreate(ExpenseFields):
    pass


class ExpenseUpdate(ORMModel):
    transaction_type: Literal["income", "expense"] | None = None
    amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    category: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = None
    transaction_date: date | None = None


class ExpenseRead(ExpenseFields):
    id: UUID
    created_at: datetime
