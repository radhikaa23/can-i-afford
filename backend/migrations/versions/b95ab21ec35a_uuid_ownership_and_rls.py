"""add UUID ownership foreign keys and row-level security

Revision ID: b95ab21ec35a
Revises: a41d8e7c9f02
Create Date: 2026-12-26

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "b95ab21ec35a"
down_revision: Union[str, Sequence[str], None] = "a41d8e7c9f02"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = (
    "profiles",
    "expenses",
    "goals",
    "budgets",
    "alerts",
    "conversations",
    "messages",
    "approval_requests",
)
API_ROLE = "can_i_afford_api"


def upgrade() -> None:
    for table in TABLES:
        op.alter_column(
            table,
            "user_id",
            existing_type=sa.String(),
            type_=postgresql.UUID(as_uuid=True),
            existing_nullable=False,
            postgresql_using="user_id::uuid",
        )
        op.create_foreign_key(
            f"fk_{table}_user_id_auth_users",
            table,
            "users",
            ["user_id"],
            ["id"],
            source_schema="public",
            referent_schema="auth",
            ondelete="CASCADE",
        )

    op.execute(f"GRANT USAGE ON SCHEMA public, auth TO {API_ROLE}")
    op.execute(f"GRANT EXECUTE ON FUNCTION auth.uid() TO {API_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON TABLE public.profiles TO {API_ROLE}")
    for table in ("expenses", "goals", "budgets", "conversations"):
        op.execute(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.{table} TO {API_ROLE}"
        )
    op.execute(f"GRANT SELECT, UPDATE, DELETE ON TABLE public.alerts TO {API_ROLE}")
    op.execute(f"GRANT SELECT, INSERT ON TABLE public.messages TO {API_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON TABLE public.approval_requests TO {API_ROLE}")

    for table in TABLES:
        op.execute(
            f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY"
        )
        op.execute(
            f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY"
        )

    for table in ("profiles", "expenses", "goals", "budgets", "alerts", "conversations"):
        op.execute(
            f"""
            CREATE POLICY {table}_owner_policy ON public.{table}
            FOR ALL TO {API_ROLE}
            USING (user_id = (SELECT auth.uid()))
            WITH CHECK (user_id = (SELECT auth.uid()))
            """
        )

    op.execute(
        f"""
        CREATE POLICY messages_owner_policy ON public.messages
        FOR ALL TO {API_ROLE}
        USING (
            user_id = (SELECT auth.uid())
            AND EXISTS (
                SELECT 1 FROM public.conversations c
                WHERE c.id = messages.conversation_id
                  AND c.user_id = (SELECT auth.uid())
            )
        )
        WITH CHECK (
            user_id = (SELECT auth.uid())
            AND EXISTS (
                SELECT 1 FROM public.conversations c
                WHERE c.id = messages.conversation_id
                  AND c.user_id = (SELECT auth.uid())
            )
        )
        """
    )
    op.execute(
        f"""
        CREATE POLICY approval_requests_owner_policy ON public.approval_requests
        FOR ALL TO {API_ROLE}
        USING (
            user_id = (SELECT auth.uid())
            AND (
                conversation_id IS NULL
                OR EXISTS (
                    SELECT 1 FROM public.conversations c
                    WHERE c.id = approval_requests.conversation_id
                      AND c.user_id = (SELECT auth.uid())
                )
            )
        )
        WITH CHECK (
            user_id = (SELECT auth.uid())
            AND (
                conversation_id IS NULL
                OR EXISTS (
                    SELECT 1 FROM public.conversations c
                    WHERE c.id = approval_requests.conversation_id
                      AND c.user_id = (SELECT auth.uid())
                )
            )
        )
        """
    )


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"ALTER TABLE public.{table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table} DISABLE ROW LEVEL SECURITY")
    for table in TABLES:
        policy = (
            "messages_owner_policy" if table == "messages"
            else "approval_requests_owner_policy" if table == "approval_requests"
            else f"{table}_owner_policy"
        )
        op.execute(f"DROP POLICY IF EXISTS {policy} ON public.{table}")
    for table in reversed(TABLES):
        op.drop_constraint(
            f"fk_{table}_user_id_auth_users",
            table,
            type_="foreignkey",
            schema="public",
        )
        op.alter_column(
            table,
            "user_id",
            existing_type=postgresql.UUID(as_uuid=True),
            type_=sa.String(),
            existing_nullable=False,
            postgresql_using="user_id::text",
        )
