
import uuid
from sqlalchemy import Column, String, Numeric, DateTime
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.database.connection import Base

class Profile(Base):
    __tablename__ = "profiles"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    user_id = Column(UUID(as_uuid=True), unique=True, nullable=False, index=True)

    name = Column(String, nullable=True)

    monthly_income = Column(Numeric(12, 2), default=0)

    currency = Column(String(3), default="INR")

    created_at = Column(DateTime(timezone=True), server_default=func.now())
