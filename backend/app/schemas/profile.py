from decimal import Decimal
from uuid import UUID

from pydantic import Field

from app.schemas.common import ORMModel


class ProfileUpdate(ORMModel):
    name: str | None = Field(default=None, max_length=255)
    monthly_income: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=12, decimal_places=2)
    currency: str = Field(default="INR", min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$")


class ProfileRead(ORMModel):
    id: UUID
    user_id: UUID
    name: str | None
    monthly_income: Decimal | None
    currency: str | None
