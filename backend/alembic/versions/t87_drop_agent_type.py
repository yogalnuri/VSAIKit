"""Drop the agent type column; the routing role now carries the agent stage."""

import sqlalchemy as sa
from alembic import op

revision = "t87_drop_agent_type"
down_revision = "t86_router_coordinator"
branch_labels = None
depends_on = None

AGENT_TYPES = ("coordinator", "subagent", "specialist", "reviewer")


def upgrade() -> None:
    op.drop_constraint("ck_agent_configs_agent_type", "agent_configs", type_="check")
    op.drop_column("agent_configs", "agent_type")


def downgrade() -> None:
    op.add_column(
        "agent_configs",
        sa.Column("agent_type", sa.String(length=30), nullable=False, server_default="subagent"),
    )
    values = ", ".join(f"'{item}'" for item in AGENT_TYPES)
    op.create_check_constraint("ck_agent_configs_agent_type", "agent_configs", f"agent_type IN ({values})")
