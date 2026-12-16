"""Register all cached OpenRouter models with provider names and stable UUIDs."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "n18_complete_model_catalog"
down_revision = "m07_model_catalogs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("llm_model_configs_name_key", "llm_model_configs", type_="unique")
    op.create_index(
        "uq_manual_model_name", "llm_model_configs", ["name"], unique=True,
        postgresql_where=sa.text("catalog_source IS NULL"),
    )
    # Catalog data population was removed: llm_model_catalogs and llm_model_configs are dropped in e01.


def downgrade() -> None:
    op.drop_index("uq_manual_model_name", table_name="llm_model_configs")
    op.create_unique_constraint("llm_model_configs_name_key", "llm_model_configs", ["name"])
