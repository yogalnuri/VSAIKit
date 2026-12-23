"""Install commands for MCP servers and skills shown before the user approves each step."""

from alembic import op
import sqlalchemy as sa

revision = "m01_install_commands"
down_revision = "k05_remove_legacy_agent_content"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("mcp_server_configs", "skill_packages"):
        op.add_column(table, sa.Column("install_command", sa.String(2048), nullable=False, server_default=""))


def downgrade() -> None:
    for table in ("skill_packages", "mcp_server_configs"):
        op.drop_column(table, "install_command")
