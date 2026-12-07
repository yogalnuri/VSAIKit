"""Persist project-local lists of AI models."""

from alembic import op
import sqlalchemy as sa

revision = "r52_project_models"
down_revision = "q41_project_assignments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_models",
        sa.Column("id", sa.Uuid(), nullable=False, primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("model_id", sa.Uuid(), sa.ForeignKey("llm_model_configs.id", ondelete="RESTRICT"), nullable=False),
        sa.UniqueConstraint("project_id", "model_id", name="uq_project_model"),
    )


def downgrade() -> None:
    op.drop_table("project_models")
