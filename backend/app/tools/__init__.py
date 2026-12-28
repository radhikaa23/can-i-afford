"""Public tool registry used by the AI agents and AgentService.

Tool implementations remain in their focused modules. This module only
assembles the appropriate existing tools and binds repository-backed tools
to the authenticated user passed in by the backend.
"""

from __future__ import annotations

from typing import Literal

from langchain_core.tools import StructuredTool

from app.tools._common import FinancialRepository
from app.tools.budget_tools import get_budget_tools
from app.tools.context_tools import create_context_tools
from app.tools.expense_tools import create_expense_tools
from app.tools.goal_tools import get_goal_tools
from app.tools.purchase_tools import get_purchase_tools
from app.tools.spending_tools import create_spending_tools

AgentName = Literal["coordinator", "goal_planner", "purchase_advisor", "spending_watch"]


def build_agent_tools(
    agent_name: AgentName,
    repository: FinancialRepository,
    user_id: str,
) -> list[StructuredTool]:
    """Build tool instances for one agent, scoped to a verified user.

    The user ID is bound in repository-backed tool closures. It is never an
    argument exposed to the model as a selectable tool field.
    """
    if repository is None:
        raise ValueError("repository is required")
    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError("authenticated user_id must be a non-empty string")

    context_tools = create_context_tools(repository, user_id)

    if agent_name == "coordinator":
        return context_tools
    if agent_name == "goal_planner":
        return [*context_tools, *get_goal_tools()]
    if agent_name == "purchase_advisor":
        return [*context_tools, *create_expense_tools(repository, user_id), *get_purchase_tools()]
    if agent_name == "spending_watch":
        return [
            *context_tools,
            *create_expense_tools(repository, user_id),
            *create_spending_tools(repository, user_id),
            *get_budget_tools(),
        ]

    raise ValueError(f"Unsupported agent name: {agent_name}")


__all__ = ["AgentName", "FinancialRepository", "build_agent_tools"]
