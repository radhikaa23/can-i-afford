
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from dotenv import dotenv_values
from sqlalchemy import create_engine

from app.core.config import BACKEND_DIR
from app.database.connection import Base
from app.models import Profile

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata
MIGRATION_DATABASE_URL = dotenv_values(BACKEND_DIR / ".env.migrations").get(
    "MIGRATION_DATABASE_URL"
)
if not MIGRATION_DATABASE_URL:
    raise ValueError(
        "MIGRATION_DATABASE_URL must be set in backend/.env.migrations for Alembic."
    )
migration_engine = create_engine(MIGRATION_DATABASE_URL, pool_pre_ping=True)


def run_migrations_offline():
    context.configure(
        url=MIGRATION_DATABASE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    with migration_engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
