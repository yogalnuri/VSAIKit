import uuid
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.resource_lifecycle import ResourceLifecycle


class AgentConfig(ResourceLifecycle, Base):
    __tablename__ = "agent_configs"
    __table_args__ = (
        CheckConstraint("NOT (agent_sections ? 'legacy_instructions')", name="ck_agent_sections_no_legacy_instructions"),
    )

    name: Mapped[str] = mapped_column(String(100), unique=True)
    role: Mapped[str] = mapped_column(String(50))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    prompt_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("prompt_templates.id", ondelete="RESTRICT"), nullable=True
    )
    allowed_mcp_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    mcp_tools_json: Mapped[dict[str, list[str]]] = mapped_column(JSONB, default=dict, server_default="{}")
    requires_approval: Mapped[bool] = mapped_column(Boolean, default=False)
    temperature: Mapped[float] = mapped_column(Float, default=0.2, server_default="0.2")
    max_tokens: Mapped[int] = mapped_column(Integer, default=4096, server_default="4096")
    tools: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    agent_sections: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict, server_default="{}")
    routing_instructions: Mapped[str] = mapped_column(Text, default="", server_default="")
    response_template: Mapped[str] = mapped_column(Text, default="", server_default="")
    response_template_name: Mapped[str] = mapped_column(String(255), default="", server_default="")
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")


class AgentVersion(Base):
    __tablename__ = "agent_versions"
    __table_args__ = (
        UniqueConstraint("agent_id", "version", name="uq_agent_version"),
        CheckConstraint("version >= 1", name="ck_agent_version_positive"),
        CheckConstraint(
            "source_version IS NULL OR (source_version >= 1 AND source_version < version)",
            name="ck_agent_version_source",
        ),
    )

    agent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_configs.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    source_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
