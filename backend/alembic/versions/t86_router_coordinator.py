"""Mark the router agent as coordinator, since it selects the agents that run next."""

from alembic import op

revision = "t86_router_coordinator"
down_revision = "t85_agent_type"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE agent_configs SET agent_type = 'coordinator' WHERE role = 'router'")


def downgrade() -> None:
    op.execute("UPDATE agent_configs SET agent_type = 'subagent' WHERE role = 'router'")
