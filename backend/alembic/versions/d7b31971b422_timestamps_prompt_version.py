"""Add common timestamps and protect prompt versions.

Revision ID: d7b31971b422
Revises: 84122d4caf0b
"""

from alembic import op
import sqlalchemy as sa

revision = "d7b31971b422"
down_revision = "84122d4caf0b"
branch_labels = None
depends_on = None

TABLES = (
    "users",
    "llm_model_configs",
    "prompt_templates",
    "mcp_server_configs",
    "agent_configs",
    "knowledge_chunks",
    "execution_runs",
)


def upgrade() -> None:
    for table in TABLES:
        op.add_column(
            table, sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)
        )
        op.add_column(
            table, sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)
        )
    op.create_unique_constraint("uq_prompt_slug_version", "prompt_templates", ["slug", "version"])


def downgrade() -> None:
    op.drop_constraint("uq_prompt_slug_version", "prompt_templates", type_="unique")
    for table in reversed(TABLES):
        op.drop_column(table, "updated_at")
        op.drop_column(table, "created_at")
