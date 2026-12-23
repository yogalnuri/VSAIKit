import uuid

from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.domain.knowledge import EMBEDDING_MODEL
from app.domain.rag import DEFAULT_RAG_BASE_URL


class RagDefinition(Base):
    __tablename__ = "rag_definitions"

    name: Mapped[str] = mapped_column(String(200), unique=True)
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    base_url: Mapped[str] = mapped_column(String(500), default=DEFAULT_RAG_BASE_URL, server_default=DEFAULT_RAG_BASE_URL)
    embedding_model: Mapped[str] = mapped_column(String(150), default=EMBEDDING_MODEL, server_default=EMBEDDING_MODEL)
    created_by: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
