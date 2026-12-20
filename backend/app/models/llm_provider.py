import uuid

from sqlalchemy import Boolean, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class LLMProvider(Base):
    __tablename__ = "llm_providers"

    kind: Mapped[str] = mapped_column(String(50), unique=True)
    display_name: Mapped[str] = mapped_column(String(200))
    base_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    is_local: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    auth_type: Mapped[str] = mapped_column(String(30), default="api_key", server_default="api_key")
    created_by: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="", server_default="")
