import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


BACKEND_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BACKEND_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    database_url: str | None
    supabase_url: str | None
    supabase_publishable_key: str | None
    frontend_origins: tuple[str, ...]


settings = Settings(
    database_url=os.getenv("DATABASE_URL"),
    supabase_url=os.getenv("SUPABASE_URL"),
    supabase_publishable_key=os.getenv("SUPABASE_PUBLISHABLE_KEY"),
    frontend_origins=tuple(
        origin.strip()
        for origin in os.getenv(
            "FRONTEND_ORIGINS",
            "http://localhost:3000,http://127.0.0.1:3000",
        ).split(",")
        if origin.strip()
    ),
)
