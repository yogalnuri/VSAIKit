"""Project-local assignments without modifying shared agents."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "q41_project_assignments"
down_revision = "p30_mcp_registry_bindings"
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
        "projects", *base_columns(),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
    )
    op.create_index("ix_projects_owner_id", "projects", ["owner_id"])
    for table, column, target, constraint in (
        ("project_prompts", "prompt_id", "prompt_templates", "uq_project_prompt"),
        ("project_skills", "skill_id", "skill_packages", "uq_project_skill"),
        ("project_mcps", "server_id", "mcp_server_configs", "uq_project_mcp"),
    ):
        columns = [
            *base_columns(),
            sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column(column, sa.Uuid(), sa.ForeignKey(f"{target}.id", ondelete="RESTRICT"), nullable=False),
        ]
        if table == "project_mcps":
            columns.append(sa.Column("tools_json", postgresql.JSONB(), nullable=False, server_default="[]"))
        op.create_table(table, *columns, sa.UniqueConstraint("project_id", column, name=constraint))
    op.create_table(
        "project_agents", *base_columns(),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("agent_id", sa.Uuid(), sa.ForeignKey("agent_configs.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("prompt_id", sa.Uuid(), nullable=True),
        sa.UniqueConstraint("project_id", "agent_id", name="uq_project_agent"),
        sa.ForeignKeyConstraint(
            ["project_id", "prompt_id"], ["project_prompts.project_id", "project_prompts.prompt_id"],
            name="fk_project_agent_prompt", ondelete="RESTRICT",
        ),
    )
    for table, column, parent, suffix in (
        ("project_agent_skills", "skill_id", "project_skills", "skill"),
        ("project_agent_mcps", "server_id", "project_mcps", "mcp"),
    ):
        columns = [
            *base_columns(), sa.Column("project_id", sa.Uuid(), nullable=False),
            sa.Column("agent_id", sa.Uuid(), nullable=False),
            sa.Column(column, sa.Uuid(), nullable=False),
        ]
        if table == "project_agent_mcps":
            columns.append(sa.Column("tools_json", postgresql.JSONB(), nullable=False, server_default="[]"))
        op.create_table(
            table, *columns,
            sa.UniqueConstraint("project_id", "agent_id", column, name=f"uq_project_agent_{suffix}"),
            sa.ForeignKeyConstraint(
                ["project_id", "agent_id"], ["project_agents.project_id", "project_agents.agent_id"],
                name=f"fk_project_agent_{suffix}_agent", ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["project_id", column], [f"{parent}.project_id", f"{parent}.{column}"],
                name=f"fk_project_agent_{suffix}_{'server' if suffix == 'mcp' else 'skill'}", ondelete="RESTRICT",
            ),
        )


def downgrade() -> None:
    for table in (
        "project_agent_mcps", "project_agent_skills", "project_agents",
        "project_mcps", "project_skills", "project_prompts", "projects",
    ):
        op.drop_table(table)
