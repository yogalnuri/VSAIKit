"""Persist declared model endpoints separately from the original metadata."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from app.domain.model_catalog import catalog_endpoints

revision = "o29_model_endpoints"
down_revision = "n18_complete_model_catalog"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "llm_model_configs",
        sa.Column("endpoints", postgresql.JSONB(), nullable=False, server_default="[]"),
    )
    models = sa.table(
        "llm_model_configs", sa.column("id", postgresql.UUID()),
        sa.column("metadata_json", postgresql.JSONB()), sa.column("endpoints", postgresql.JSONB()),
    )
    connection = op.get_bind()
    for item in connection.execute(sa.select(models.c.id, models.c.metadata_json)).mappings():
        connection.execute(
            models.update().where(models.c.id == item["id"]).values(
                endpoints=catalog_endpoints(item["metadata_json"]),
            )
        )


def downgrade() -> None:
    op.drop_column("llm_model_configs", "endpoints")
