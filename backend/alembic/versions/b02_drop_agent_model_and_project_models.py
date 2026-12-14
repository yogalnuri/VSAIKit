"""Move agent models into project assignments and drop the agent-level and project-level model lists."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "b02_agent_project_models"
down_revision = "a01_llm_providers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table("project_models")
    op.drop_column("agent_configs", "llm_model_id")


def downgrade() -> None:
    op.add_column("agent_configs", sa.Column("llm_model_id", postgresql.UUID(), nullable=True))
    op.create_foreign_key(
        "fk_agent_preferred_model", "agent_configs", "llm_model_configs", ["llm_model_id"], ["id"],
        ondelete="RESTRICT",
    )
    op.create_table(
        "project_models",
        sa.Column("id", sa.Uuid(), nullable=False, primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("model_id", sa.Uuid(), sa.ForeignKey("llm_model_configs.id", ondelete="RESTRICT"), nullable=False),
        sa.UniqueConstraint("project_id", "model_id", name="uq_project_model"),
    )
