"""Add global LLM provider catalog and per-project provider and agent model assignments."""

from alembic import op
import sqlalchemy as sa

revision = "a01_llm_providers"
down_revision = "z06_execution_project"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "llm_providers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.String(50), nullable=False, unique=True),
        sa.Column("display_name", sa.String(200), nullable=False),
        sa.Column("base_url", sa.String(500), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
    )
    op.create_table(
        "project_llm_providers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider_kind", sa.String(50), nullable=False),
        sa.UniqueConstraint("project_id", "provider_kind", name="uq_project_llm_provider"),
    )
    op.create_table(
        "project_agent_models",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("agent_id", sa.Uuid(), sa.ForeignKey("agent_configs.id", ondelete="RESTRICT"), nullable=False),
        sa.Column(
            "llm_model_id", sa.Uuid(), sa.ForeignKey("llm_model_configs.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.UniqueConstraint("project_id", "agent_id", name="uq_project_agent_model"),
        sa.ForeignKeyConstraint(
            ["project_id", "agent_id"], ["project_agents.project_id", "project_agents.agent_id"],
            name="fk_project_agent_model_agent", ondelete="CASCADE",
        ),
    )


def downgrade() -> None:
    op.drop_table("project_agent_models")
    op.drop_table("project_llm_providers")
    op.drop_table("llm_providers")
