
import json

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, declarative_base, sessionmaker
from fastapi import Depends

from app.core.config import settings
from app.core.auth import CurrentUser, get_current_user

DATABASE_URL = settings.database_url

if not DATABASE_URL:
    raise ValueError("DATABASE_URL is missing from the .env file")

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True
)

class UserScopedSession(Session):
    """Session that applies authenticated Supabase claims at each transaction."""


SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
    bind=engine,
    class_=UserScopedSession,
)

Base = declarative_base()


@event.listens_for(UserScopedSession, "after_begin")
def apply_transaction_user_claims(session, transaction, connection):
    user_id = session.info.get("auth_user_id")
    if user_id is None:
        return

    user_id = str(user_id)
    claims = json.dumps({"sub": user_id, "role": "authenticated", "aud": "authenticated"})
    connection.execute(
        text("SELECT set_config('request.jwt.claim.sub', :user_id, true)"),
        {"user_id": user_id},
    )
    connection.execute(
        text("SELECT set_config('request.jwt.claims', :claims, true)"),
        {"claims": claims},
    )


def get_db(current_user: CurrentUser = Depends(get_current_user)):
    db = SessionLocal()
    db.info["auth_user_id"] = current_user["id"]
    try:
        yield db
    finally:
        db.close()
