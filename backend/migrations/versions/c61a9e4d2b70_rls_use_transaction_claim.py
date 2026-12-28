"""use transaction-local identity claims in RLS policies

Revision ID: c61a9e4d2b70
Revises: b95ab21ec35a
Create Date: 2026-12-26

"""
from typing import Sequence, Union

from alembic import op


revision: str = "c61a9e4d2b70"
down_revision: Union[str, Sequence[str], None] = "b95ab21ec35a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

API_ROLE = "can_i_afford_api"
USER_ID = "(SELECT NULLIF(current_setting('request.jwt.claim.sub', true), '')::uuid)"


def upgrade() -> None:
    for table in (
        "profiles",
        "expenses",
        "goals",
        "budgets",
        "alerts",
        "conversations",
    ):
        op.execute(f"DROP POLICY IF EXISTS {table}_owner_policy ON public.{table}")
        op.execute(
            f"""
            CREATE POLICY {table}_owner_policy ON public.{table}
            FOR ALL TO {API_ROLE}
            USING (user_id = {USER_ID})
            WITH CHECK (user_id = {USER_ID})
            """
        )

    op.execute("DROP POLICY IF EXISTS messages_owner_policy ON public.messages")
    op.execute(
        f"""
        CREATE POLICY messages_owner_policy ON public.messages
        FOR ALL TO {API_ROLE}
        USING (
            user_id = {USER_ID}
            AND EXISTS (
                SELECT 1 FROM public.conversations c
                WHERE c.id = messages.conversation_id
                  AND c.user_id = {USER_ID}
            )
        )
        WITH CHECK (
            user_id = {USER_ID}
            AND EXISTS (
                SELECT 1 FROM public.conversations c
                WHERE c.id = messages.conversation_id
                  AND c.user_id = {USER_ID}
            )
        )
        """
    )

    op.execute("DROP POLICY IF EXISTS approval_requests_owner_policy ON public.approval_requests")
    op.execute(
        f"""
        CREATE POLICY approval_requests_owner_policy ON public.approval_requests
        FOR ALL TO {API_ROLE}
        USING (
            user_id = {USER_ID}
            AND (
                conversation_id IS NULL
                OR EXISTS (
                    SELECT 1 FROM public.conversations c
                    WHERE c.id = approval_requests.conversation_id
                      AND c.user_id = {USER_ID}
                )
            )
        )
        WITH CHECK (
            user_id = {USER_ID}
            AND (
                conversation_id IS NULL
                OR EXISTS (
                    SELECT 1 FROM public.conversations c
                    WHERE c.id = approval_requests.conversation_id
                      AND c.user_id = {USER_ID}
                )
            )
        )
        """
    )


def downgrade() -> None:
    for table in (
        "profiles",
        "expenses",
        "goals",
        "budgets",
        "alerts",
        "conversations",
    ):
        op.execute(f"DROP POLICY IF EXISTS {table}_owner_policy ON public.{table}")
        op.execute(
            f"""
            CREATE POLICY {table}_owner_policy ON public.{table}
            FOR ALL TO {API_ROLE}
            USING (user_id = (SELECT auth.uid()))
            WITH CHECK (user_id = (SELECT auth.uid()))
            """
        )
    op.execute("DROP POLICY IF EXISTS messages_owner_policy ON public.messages")
    op.execute("DROP POLICY IF EXISTS approval_requests_owner_policy ON public.approval_requests")
