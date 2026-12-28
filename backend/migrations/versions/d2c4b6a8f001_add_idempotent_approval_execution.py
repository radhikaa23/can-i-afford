"""add idempotent approval execution and dashboard event keys

Revision ID: d2c4b6a8f001
Revises: c61a9e4d2b70
Create Date: 2026-12-27
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "d2c4b6a8f001"
down_revision: Union[str, Sequence[str], None] = "c61a9e4d2b70"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("GRANT INSERT ON TABLE public.alerts TO can_i_afford_api")
    op.add_column("approval_requests", sa.Column("idempotency_key", sa.String(length=64), nullable=True))
    op.add_column(
        "approval_requests",
        sa.Column("execution_result", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.create_index("ix_approval_requests_idempotency_key", "approval_requests", ["idempotency_key"], unique=True)
    op.add_column("alerts", sa.Column("event_key", sa.String(length=64), nullable=True))
    op.create_index("ix_alerts_event_key", "alerts", ["event_key"], unique=True)

    # The approved payload and its action/key must remain exactly as reviewed.
    op.execute("DROP TRIGGER IF EXISTS approval_proposal_immutable ON approval_requests")
    op.execute("DROP FUNCTION IF EXISTS prevent_approval_proposal_change()")
    op.execute(
        """
        CREATE FUNCTION prevent_approval_proposal_change() RETURNS trigger AS $$
        BEGIN
            IF NEW.proposal_data IS DISTINCT FROM OLD.proposal_data
               OR NEW.action_type IS DISTINCT FROM OLD.action_type
               OR NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key THEN
                RAISE EXCEPTION 'approval proposal is immutable';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER approval_proposal_immutable
        BEFORE UPDATE OF proposal_data, action_type, idempotency_key ON approval_requests
        FOR EACH ROW EXECUTE FUNCTION prevent_approval_proposal_change();
        """
    )


def downgrade() -> None:
    op.execute("REVOKE INSERT ON TABLE public.alerts FROM can_i_afford_api")
    op.execute("DROP TRIGGER IF EXISTS approval_proposal_immutable ON approval_requests")
    op.execute("DROP FUNCTION IF EXISTS prevent_approval_proposal_change()")
    op.drop_index("ix_alerts_event_key", table_name="alerts")
    op.drop_column("alerts", "event_key")
    op.drop_index("ix_approval_requests_idempotency_key", table_name="approval_requests")
    op.drop_column("approval_requests", "execution_result")
    op.drop_column("approval_requests", "idempotency_key")
    op.execute(
        """
        CREATE FUNCTION prevent_approval_proposal_change() RETURNS trigger AS $$
        BEGIN
            IF NEW.proposal_data IS DISTINCT FROM OLD.proposal_data THEN
                RAISE EXCEPTION 'approval proposal_data is immutable';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER approval_proposal_immutable
        BEFORE UPDATE OF proposal_data ON approval_requests
        FOR EACH ROW EXECUTE FUNCTION prevent_approval_proposal_change();
        """
    )
