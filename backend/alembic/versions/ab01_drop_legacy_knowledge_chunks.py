"""Remove the legacy knowledge_chunks table; retrieval now lives in the per-RAG services.

The upgrade refuses to run while rows remain, so documents must be migrated to a RAG
service first (rag-service/scripts/migrate_legacy_knowledge.py).
"""

from alembic import op
import pgvector.sqlalchemy
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "ab01_drop_knowledge"
down_revision = "aa03_microsoft_copilot_connector"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    if connection.scalar(sa.text("SELECT EXISTS (SELECT 1 FROM knowledge_chunks)")):
        raise RuntimeError(
            "knowledge_chunks still contains rows; migrate them with rag-service/scripts/migrate_legacy_knowledge.py first"
        )
    op.drop_table("knowledge_chunks")


def downgrade() -> None:
    # Restores the structure only; the data was moved to the RAG services and is not restored.
    op.create_table(
        "knowledge_chunks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("source_name", sa.String(length=255), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("embedding", pgvector.sqlalchemy.vector.VECTOR(dim=384), nullable=True),
        sa.Column("project_id", sa.UUID(), nullable=True),
        sa.Column("agent_id", sa.UUID(), nullable=True),
        sa.Column("embedding_model", sa.String(150), nullable=False,
                  server_default="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE", name="fk_knowledge_project"),
        sa.ForeignKeyConstraint(["agent_id"], ["agent_configs.id"], ondelete="CASCADE", name="fk_knowledge_agent"),
        sa.CheckConstraint("agent_id IS NULL OR project_id IS NOT NULL", name="ck_knowledge_agent_project"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_knowledge_chunks_source_name", "knowledge_chunks", ["source_name"])
    op.create_index("ix_knowledge_chunks_project_id", "knowledge_chunks", ["project_id"])
    op.create_index("ix_knowledge_chunks_agent_id", "knowledge_chunks", ["agent_id"])
