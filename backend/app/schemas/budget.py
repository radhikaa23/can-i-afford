from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.common import ORMModel


class BudgetFields(ORMModel):
    category: str = Field(min_length=1, max_length=100)
    budget_amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    period: Literal["weekly", "monthly"]
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def validate_date_range(self):
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        return self


class BudgetCreate(BudgetFields):
    pass


class BudgetUpdate(ORMModel):
    category: str | None = Field(default=None, min_length=1, max_length=100)
    budget_amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    period: Literal["weekly", "monthly"] | None = None
    start_date: date | None = None
    end_date: date | None = None


class BudgetRead(BudgetFields):
    id: UUID
    created_at: datetime
