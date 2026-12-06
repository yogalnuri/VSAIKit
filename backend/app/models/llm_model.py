from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class LLMModelConfig(Base):
    __tablename__ = "llm_model_configs"
    __table_args__ = (
        UniqueConstraint("catalog_source", "model_identifier", name="uq_model_catalog_identifier"),
        Index("uq_manual_model_name", "name", unique=True, postgresql_where=text("catalog_source IS NULL")),
    )

    name: Mapped[str] = mapped_column(String(1024))
    provider: Mapped[str] = mapped_column(String(50))
    model_identifier: Mapped[str] = mapped_column(String(1024))
    temperature: Mapped[float] = mapped_column(Float, default=0.2)
    max_tokens: Mapped[int] = mapped_column(Integer, default=4096)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    catalog_source: Mapped[str | None] = mapped_column(
        ForeignKey("llm_model_catalogs.source", ondelete="RESTRICT"), nullable=True,
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    endpoints: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")


class LLMModelCatalog(Base):
    __tablename__ = "llm_model_catalogs"

    source: Mapped[str] = mapped_column(String(32), unique=True)
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
