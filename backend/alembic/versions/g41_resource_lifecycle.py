"""Add drafts, templates and recoverable deletion."""

from alembic import op
import sqlalchemy as sa

revision = "g41_resource_lifecycle"
down_revision = "f36e4d8c29a1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("agent_configs", "prompt_templates", "skill_packages"):
        op.add_column(table, sa.Column("is_draft", sa.Boolean(), nullable=False, server_default=sa.false()))
        op.add_column(table, sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
        op.add_column(table, sa.Column("template_content", sa.Text(), nullable=False, server_default=""))
    op.alter_column("agent_configs", "llm_model_id", nullable=True)
    op.alter_column("agent_configs", "prompt_id", nullable=True)


def downgrade() -> None:
    op.alter_column("agent_configs", "prompt_id", nullable=False)
    op.alter_column("agent_configs", "llm_model_id", nullable=False)
    for table in ("skill_packages", "prompt_templates", "agent_configs"):
        for column in ("template_content", "deleted_at", "is_draft"):
            op.drop_column(table, column)
