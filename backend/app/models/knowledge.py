from typing import Any
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import CheckConstraint, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.domain.knowledge import EMBEDDING_DIMENSIONS, EMBEDDING_MODEL


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (CheckConstraint("agent_id IS NULL OR project_id IS NOT NULL", name="ck_knowledge_agent_project"),)

    project_id: Mapped[UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    agent_id: Mapped[UUID | None] = mapped_column(ForeignKey("agent_configs.id", ondelete="CASCADE"), index=True)
    embedding_model: Mapped[str] = mapped_column(String(150), default=EMBEDDING_MODEL, server_default=EMBEDDING_MODEL)

    source_name: Mapped[str] = mapped_column(String(255), index=True)
    content: Mapped[str] = mapped_column(Text)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIMENSIONS), nullable=True)
