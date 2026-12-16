"""Persist declared model endpoints separately from the original metadata."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "o29_model_endpoints"
down_revision = "n18_complete_model_catalog"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "llm_model_configs",
        sa.Column("endpoints", postgresql.JSONB(), nullable=False, server_default="[]"),
    )


def downgrade() -> None:
    op.drop_column("llm_model_configs", "endpoints")
