"""Register all cached OpenRouter models with provider names and stable UUIDs."""

from uuid import uuid4

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from app.domain.model_catalog import openrouter_entries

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
    connection = op.get_bind()
    catalogs = sa.table(
        "llm_model_catalogs", sa.column("source", sa.String()), sa.column("payload", postgresql.JSONB()),
    )
    payload = connection.execute(
        sa.select(catalogs.c.payload).where(catalogs.c.source == "openrouter")
    ).scalar_one_or_none()
    if payload is None:
        return
    models = sa.table(
        "llm_model_configs", sa.column("id", postgresql.UUID()), sa.column("name", sa.String()),
        sa.column("provider", sa.String()), sa.column("model_identifier", sa.String()),
        sa.column("catalog_source", sa.String()), sa.column("metadata_json", postgresql.JSONB()),
        sa.column("is_available", sa.Boolean()), sa.column("temperature", sa.Float()),
        sa.column("max_tokens", sa.Integer()), sa.column("is_default", sa.Boolean()),
    )
    rows = list(connection.execute(
        sa.select(models).where(models.c.provider == "openrouter").order_by(models.c.id)
    ).mappings())
    connection.execute(models.update().where(models.c.catalog_source == "openrouter").values(is_available=False))
    for entry in openrouter_entries(payload):
        candidates = [row for row in rows if row["model_identifier"] == entry.model_identifier]
        current = next((row for row in candidates if row["catalog_source"] == "openrouter"), None)
        if current is None:
            current = next(iter(candidates), None)
        values = {
            "name": entry.name, "provider": "openrouter", "model_identifier": entry.model_identifier,
            "catalog_source": "openrouter", "metadata_json": entry.metadata, "is_available": True,
        }
        if current is None:
            connection.execute(models.insert().values(
                **values, id=uuid4(), temperature=0.2, max_tokens=entry.max_tokens, is_default=False,
            ))
        else:
            connection.execute(models.update().where(models.c.id == current["id"]).values(**values))


def downgrade() -> None:
    op.drop_index("uq_manual_model_name", table_name="llm_model_configs")
    op.create_unique_constraint("llm_model_configs_name_key", "llm_model_configs", ["name"])
