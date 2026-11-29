import uuid

from sqlalchemy import Boolean, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AgentConfig(Base):
    __tablename__ = "agent_configs"

    name: Mapped[str] = mapped_column(String(100), unique=True)
    role: Mapped[str] = mapped_column(String(50))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    llm_model_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("llm_model_configs.id", ondelete="RESTRICT")
    )
    prompt_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("prompt_templates.id", ondelete="RESTRICT")
    )
    allowed_mcp_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    requires_approval: Mapped[bool] = mapped_column(Boolean, default=False)
