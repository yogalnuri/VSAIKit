"""Drop per-agent model assignments; models are chosen in the extension per provider."""

from alembic import op
import sqlalchemy as sa

revision = "d01_drop_project_agent_models"
down_revision = "c01_fixed_provider_catalog"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table("project_agent_models")


def downgrade() -> None:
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
