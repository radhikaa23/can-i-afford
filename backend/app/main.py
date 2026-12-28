from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.core.config import settings
from app.database.connection import engine
from app.api.routes.alerts import router as alerts_router
from app.api.routes.approval_requests import router as approval_requests_router
from app.api.routes.budgets import router as budgets_router
from app.api.routes.chat import router as chat_router
from app.api.routes.conversations import router as conversations_router
from app.api.routes.expenses import router as expenses_router
from app.api.routes.goals import router as goals_router
from app.api.routes.profiles import api_router as profile_api_router
from app.api.routes.profiles import router as profiles_router
from app.api.routes.protected import router as protected_router
from app.api.routes.dashboard import router as dashboard_router

app = FastAPI(title="Can I Afford API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.frontend_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
for router in (
    protected_router,
    profiles_router,
    expenses_router,
    goals_router,
    budgets_router,
    alerts_router,
    conversations_router,
    approval_requests_router,
    chat_router,
):
    app.include_router(router)

# Keep the original paths available while exposing the documented /api paths.
for router in (expenses_router, goals_router, budgets_router):
    app.include_router(router, prefix="/api")
app.include_router(profile_api_router)
app.include_router(dashboard_router)


@app.get("/")
def home():
    return {"message": "Welcome to Can I Afford!"}


@app.get("/health")
def health():
    return {"status": "Backend is running"}


@app.get("/health/db")
def database_health():
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "Database connected successfully"}
