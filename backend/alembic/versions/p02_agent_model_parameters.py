"""Add temperature and max_tokens to agents and their project assignments."""

import sqlalchemy as sa
from alembic import op

revision = "p02_agent_model_parameters"
down_revision = "p01_llm_provider_timestamps"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("agent_configs", "project_agents"):
        op.add_column(table, sa.Column("temperature", sa.Float(), server_default="0.2", nullable=False))
        op.add_column(table, sa.Column("max_tokens", sa.Integer(), server_default="4096", nullable=False))


def downgrade() -> None:
    for table in ("agent_configs", "project_agents"):
        op.drop_column(table, "max_tokens")
        op.drop_column(table, "temperature")
