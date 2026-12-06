"""MCP registry, connection metadata and scoped tool selections."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "p30_mcp_registry_bindings"
down_revision = "o29_model_endpoints"
branch_labels = None
depends_on = None


def base_columns():
    return [
        sa.Column("id", sa.Uuid(), nullable=False, primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "mcp_registry_entries", *base_columns(),
        sa.Column("registry_name", sa.String(200), nullable=False, unique=True),
        sa.Column("title", sa.String(1024), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("version", sa.String(255), nullable=False),
        sa.Column("packages", postgresql.JSONB(), nullable=False),
        sa.Column("remotes", postgresql.JSONB(), nullable=False),
        sa.Column("metadata_json", postgresql.JSONB(), nullable=False),
        sa.Column("is_available", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "mcp_registry_catalogs", *base_columns(),
        sa.Column("source", sa.String(30), nullable=False, unique=True),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
    )
    op.alter_column("mcp_server_configs", "name", type_=sa.String(1024))
    op.alter_column("mcp_server_configs", "command_or_url", type_=sa.String(2048))
    for column in (
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("deployment_type", sa.String(20), nullable=False, server_default="local"),
        sa.Column("registry_id", sa.Uuid(), nullable=True),
        sa.Column("discovered_tools_json", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("headers_json", postgresql.JSONB(), nullable=False, server_default="{}"),
    ):
        op.add_column("mcp_server_configs", column)
    op.create_foreign_key("fk_mcp_registry", "mcp_server_configs", "mcp_registry_entries", ["registry_id"], ["id"], ondelete="RESTRICT")
    op.execute("UPDATE mcp_server_configs SET deployment_type='remote' WHERE transport_type <> 'stdio'")
    op.add_column("agent_configs", sa.Column("mcp_tools_json", postgresql.JSONB(), nullable=False, server_default="{}"))
    op.add_column("skill_packages", sa.Column("allowed_mcp_ids", postgresql.JSONB(), nullable=False, server_default="[]"))
    op.add_column("skill_packages", sa.Column("mcp_tools_json", postgresql.JSONB(), nullable=False, server_default="{}"))
    connection = op.get_bind()
    servers = {str(row.id): row.enabled_tools_json for row in connection.execute(sa.text("SELECT id, enabled_tools_json FROM mcp_server_configs"))}
    for table, column in (("agent_configs", "allowed_mcp_ids"), ("agent_versions", "snapshot")):
        target = sa.table(table, sa.column("id", sa.Uuid()), sa.column(column, postgresql.JSONB()), sa.column("mcp_tools_json", postgresql.JSONB()))
        for row in connection.execute(sa.select(target.c.id, target.c[column])).mappings():
            value = row[column]
            ids = value if table == "agent_configs" else value.get("allowed_mcp_ids", [])
            bindings = {item: servers.get(item, []) for item in ids}
            changes = {"mcp_tools_json": bindings} if table == "agent_configs" else {"snapshot": {**value, "mcp_tools_json": bindings}}
            connection.execute(target.update().where(target.c.id == row["id"]).values(**changes))


def downgrade() -> None:
    for table, column in (("skill_packages", "mcp_tools_json"), ("skill_packages", "allowed_mcp_ids"), ("agent_configs", "mcp_tools_json")):
        op.drop_column(table, column)
    op.execute("UPDATE agent_versions SET snapshot = snapshot - 'mcp_tools_json'")
    op.drop_constraint("fk_mcp_registry", "mcp_server_configs", type_="foreignkey")
    for column in ("description", "deployment_type", "registry_id", "discovered_tools_json", "headers_json"):
        op.drop_column("mcp_server_configs", column)
    op.drop_table("mcp_registry_catalogs")
    op.drop_table("mcp_registry_entries")
