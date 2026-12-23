"""Reusable RAG definitions that projects can share."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "n01_rag_definitions"
down_revision = "m01_install_commands"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rag_definitions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("base_url", sa.String(500), nullable=False, server_default="http://localhost:8765"),
        sa.Column("embedding_model", sa.String(150), nullable=False,
                  server_default="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"),
        sa.Column("created_by", UUID(as_uuid=True), nullable=True),
    )
    op.add_column("projects", sa.Column("rag_definition_id", UUID(as_uuid=True), nullable=True))
    op.create_index("ix_projects_rag_definition_id", "projects", ["rag_definition_id"])
    op.create_foreign_key(
        "fk_projects_rag_definition_id", "projects", "rag_definitions",
        ["rag_definition_id"], ["id"], ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_projects_rag_definition_id", "projects", type_="foreignkey")
    op.drop_index("ix_projects_rag_definition_id", table_name="projects")
    op.drop_column("projects", "rag_definition_id")
    op.drop_table("rag_definitions")
