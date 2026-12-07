"""Scope knowledge by project/agent and label incompatible legacy embeddings."""

from alembic import op
import sqlalchemy as sa

revision = "s63_project_knowledge"
down_revision = "r52_project_models"
branch_labels = None
depends_on = None

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


def upgrade():
    op.add_column("knowledge_chunks", sa.Column("project_id", sa.UUID(), nullable=True))
    op.add_column("knowledge_chunks", sa.Column("agent_id", sa.UUID(), nullable=True))
    op.add_column("knowledge_chunks", sa.Column("embedding_model", sa.String(150), nullable=False,
                                               server_default="BAAI/bge-small-en-v1.5"))
    op.alter_column("knowledge_chunks", "embedding_model", server_default=MODEL)
    op.create_foreign_key("fk_knowledge_project", "knowledge_chunks", "projects", ["project_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("fk_knowledge_agent", "knowledge_chunks", "agent_configs", ["agent_id"], ["id"], ondelete="CASCADE")
    op.create_check_constraint("ck_knowledge_agent_project", "knowledge_chunks", "agent_id IS NULL OR project_id IS NOT NULL")
    op.create_index("ix_knowledge_chunks_project_id", "knowledge_chunks", ["project_id"])
    op.create_index("ix_knowledge_chunks_agent_id", "knowledge_chunks", ["agent_id"])


def downgrade():
    connection = op.get_bind()
    connection.execute(sa.text("LOCK TABLE knowledge_chunks IN ACCESS EXCLUSIVE MODE"))
    if connection.scalar(sa.text("SELECT EXISTS (SELECT 1 FROM knowledge_chunks WHERE project_id IS NOT NULL)")):
        raise RuntimeError("Cannot discard project knowledge scopes; export or remove scoped documents before downgrade")
    # Preserve original vectors; the old application cannot use multilingual ones.
    op.execute("UPDATE knowledge_chunks SET embedding = NULL WHERE embedding_model <> 'BAAI/bge-small-en-v1.5'")
    op.drop_index("ix_knowledge_chunks_agent_id", table_name="knowledge_chunks")
    op.drop_index("ix_knowledge_chunks_project_id", table_name="knowledge_chunks")
    op.drop_constraint("ck_knowledge_agent_project", "knowledge_chunks", type_="check")
    op.drop_constraint("fk_knowledge_agent", "knowledge_chunks", type_="foreignkey")
    op.drop_constraint("fk_knowledge_project", "knowledge_chunks", type_="foreignkey")
    op.drop_column("knowledge_chunks", "embedding_model")
    op.drop_column("knowledge_chunks", "agent_id")
    op.drop_column("knowledge_chunks", "project_id")
