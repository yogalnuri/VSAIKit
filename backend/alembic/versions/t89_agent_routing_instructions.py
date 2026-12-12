"""Add routing instructions to agents: how the agent chooses the child agents it calls."""

import sqlalchemy as sa
from alembic import op

revision = "t89_agent_routing_instructions"
down_revision = "t88_hierarchy_agents_reset"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "agent_configs",
        sa.Column("routing_instructions", sa.Text(), nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_column("agent_configs", "routing_instructions")
