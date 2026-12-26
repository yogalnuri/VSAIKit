"""Give timestamp columns of llm provider tables the server defaults declared by the models."""

import sqlalchemy as sa
from alembic import op

revision = "p01_llm_provider_timestamps"
down_revision = "n01_rag_definitions"
branch_labels = None
depends_on = None

TABLES = ("llm_providers", "project_llm_providers")


def upgrade() -> None:
    for table in TABLES:
        for column in ("created_at", "updated_at"):
            op.alter_column(table, column, server_default=sa.func.now())


def downgrade() -> None:
    for table in TABLES:
        for column in ("created_at", "updated_at"):
            op.alter_column(table, column, server_default=None)
