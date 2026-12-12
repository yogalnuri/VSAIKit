"""Empty existing agents so they can be recreated under the router/subagent hierarchy."""

from alembic import op

revision = "t88_hierarchy_agents_reset"
down_revision = "t87_drop_agent_type"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # project_agents references agent_configs with RESTRICT, so it must be cleared first.
    op.execute("DELETE FROM project_agents")
    op.execute("DELETE FROM agent_configs")


def downgrade() -> None:
    # Deleted agents cannot be restored; the user recreates them from the web.
    pass
