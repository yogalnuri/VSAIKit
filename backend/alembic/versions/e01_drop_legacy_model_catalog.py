"""Drop the legacy model catalog; provider models are now chosen in the extension."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "e01_drop_legacy_model_catalog"
down_revision = "d01_drop_project_agent_models"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table("llm_model_configs")
    op.drop_table("llm_model_catalogs")


def downgrade() -> None:
    op.create_table(
        "llm_model_catalogs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "llm_model_configs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(1024), nullable=False),
        sa.Column("provider", sa.String(50), nullable=False),
        sa.Column("model_identifier", sa.String(1024), nullable=False),
        sa.Column("temperature", sa.Float(), nullable=False),
        sa.Column("max_tokens", sa.Integer(), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("catalog_source", sa.String(32), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("is_available", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("endpoints", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("catalog_source", "model_identifier", name="uq_model_catalog_identifier"),
    )
