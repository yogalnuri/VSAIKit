"""Add the agent type (coordinator, subagent, specialist, reviewer) to agent configurations."""

import sqlalchemy as sa
from alembic import op

revision = "t85_agent_type"
down_revision = "s63_project_knowledge"
branch_labels = None
depends_on = None

AGENT_TYPES = ("coordinator", "subagent", "specialist", "reviewer")


def upgrade() -> None:
    op.add_column(
        "agent_configs",
        sa.Column("agent_type", sa.String(length=30), nullable=False, server_default="subagent"),
    )
    values = ", ".join(f"'{item}'" for item in AGENT_TYPES)
    op.create_check_constraint("ck_agent_configs_agent_type", "agent_configs", f"agent_type IN ({values})")


def downgrade() -> None:
    op.drop_constraint("ck_agent_configs_agent_type", "agent_configs", type_="check")
    op.drop_column("agent_configs", "agent_type")
