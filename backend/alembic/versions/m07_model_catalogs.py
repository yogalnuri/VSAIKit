"""Persist complete remote and local inventories without replacing model UUIDs."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "m07_model_catalogs"
down_revision = "l96_agent_only_models"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "llm_model_catalogs",
        sa.Column("id", postgresql.UUID(), primary_key=True),
        sa.Column("source", sa.String(32), nullable=False, unique=True),
        sa.Column("payload", postgresql.JSONB(), nullable=True),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.alter_column("llm_model_configs", "name", existing_type=sa.String(100), type_=sa.String(1024))
    op.alter_column("llm_model_configs", "model_identifier", existing_type=sa.String(150), type_=sa.String(1024))
    op.add_column("llm_model_configs", sa.Column("catalog_source", sa.String(32), nullable=True))
    op.add_column("llm_model_configs", sa.Column("metadata_json", postgresql.JSONB(), nullable=False, server_default="{}"))
    op.add_column("llm_model_configs", sa.Column("is_available", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.create_foreign_key(
        "fk_model_catalog_source", "llm_model_configs", "llm_model_catalogs",
        ["catalog_source"], ["source"], ondelete="RESTRICT",
    )
    op.create_unique_constraint("uq_model_catalog_identifier", "llm_model_configs", ["catalog_source", "model_identifier"])


def downgrade() -> None:
    op.drop_constraint("uq_model_catalog_identifier", "llm_model_configs", type_="unique")
    op.drop_constraint("fk_model_catalog_source", "llm_model_configs", type_="foreignkey")
    for column in ("is_available", "metadata_json", "catalog_source"):
        op.drop_column("llm_model_configs", column)
    op.alter_column("llm_model_configs", "model_identifier", existing_type=sa.String(1024), type_=sa.String(150))
    op.alter_column("llm_model_configs", "name", existing_type=sa.String(1024), type_=sa.String(100))
    op.drop_table("llm_model_catalogs")
