"""Store each agent template subpoint and migrate existing profiles."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from app.domain.agent_template import adapt_legacy_template

revision = "h52_agent_template_sections"
down_revision = "g41_resource_lifecycle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_configs", sa.Column(
        "tools", postgresql.JSONB(), nullable=False, server_default="[]",
    ))
    op.add_column("agent_configs", sa.Column(
        "agent_sections", postgresql.JSONB(), nullable=False, server_default="{}",
    ))
    agents = sa.table(
        "agent_configs", sa.column("id", postgresql.UUID()),
        sa.column("role", sa.String()), sa.column("description", sa.Text()),
        sa.column("template_content", sa.Text()), sa.column("allowed_mcp_ids", postgresql.JSONB()),
        sa.column("tools", postgresql.JSONB()), sa.column("agent_sections", postgresql.JSONB()),
    )
    connection = op.get_bind()
    servers = dict(connection.execute(sa.text("SELECT id::text, name FROM mcp_server_configs")).all())
    for agent in connection.execute(sa.select(agents)).mappings():
        connection.execute(
            agents.update().where(agents.c.id == agent["id"]).values(
                tools=[servers[item_id] for item_id in agent["allowed_mcp_ids"] if item_id in servers],
                agent_sections=adapt_legacy_template(
                    agent["template_content"], agent["role"], agent["description"],
                ),
            )
        )


def downgrade() -> None:
    op.drop_column("agent_configs", "agent_sections")
    op.drop_column("agent_configs", "tools")
