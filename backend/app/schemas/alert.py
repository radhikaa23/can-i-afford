from datetime import datetime
from typing import Literal
from uuid import UUID

from app.schemas.common import ORMModel


class AlertRead(ORMModel):
    id: UUID
    alert_type: str
    title: str
    message: str
    is_read: bool
    created_at: datetime


class AlertReadUpdate(ORMModel):
    is_read: bool


AlertType = Literal["overspending", "goal_risk"]
