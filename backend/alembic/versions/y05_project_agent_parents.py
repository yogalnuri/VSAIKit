"""Persist project-scoped parent links between router, type 1 and type 2 agents."""

from alembic import op
import sqlalchemy as sa

revision = "y05_project_agent_parents"
down_revision = "x04_publications"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_agent_parents",
        sa.Column("id", sa.Uuid(), nullable=False, primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("agent_id", sa.Uuid(), nullable=False),
        sa.Column("parent_agent_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id", "agent_id"], ["project_agents.project_id", "project_agents.agent_id"],
            name="fk_project_agent_parent_child", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "parent_agent_id"], ["project_agents.project_id", "project_agents.agent_id"],
            name="fk_project_agent_parent_parent", ondelete="CASCADE",
        ),
        sa.UniqueConstraint("project_id", "agent_id", "parent_agent_id", name="uq_project_agent_parent"),
    )


def downgrade() -> None:
    op.drop_table("project_agent_parents")
