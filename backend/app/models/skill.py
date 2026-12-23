import uuid

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.resource_lifecycle import ResourceLifecycle


class SkillPackage(ResourceLifecycle, Base):
    __tablename__ = "skill_packages"
    __table_args__ = (
        CheckConstraint(
            "format IN ('agent_skill', 'copilot_instructions', 'generic_instructions')",
            name="ck_skill_package_format",
        ),
    )

    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    format: Mapped[str] = mapped_column(String(32), nullable=False)
    entrypoint: Mapped[str] = mapped_column(String(512), nullable=False)
    install_command: Mapped[str] = mapped_column(String(2048), default="", server_default="")
    files: Mapped[dict[str, str]] = mapped_column(JSONB, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), default="", server_default="")
    license: Mapped[str] = mapped_column(String(100), default="", server_default="")
    compatibility: Mapped[str] = mapped_column(Text, default="", server_default="")
    tools: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    allowed_mcp_ids: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    mcp_tools_json: Mapped[dict[str, list[str]]] = mapped_column(JSONB, default=dict, server_default="{}")
    skill_sections: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict, server_default="{}")


class AgentSkill(Base):
    __tablename__ = "agent_skills"
    __table_args__ = (UniqueConstraint("agent_id", "skill_id", name="uq_agent_skill"),)

    agent_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agent_configs.id", ondelete="CASCADE"), nullable=False
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("skill_packages.id", ondelete="CASCADE"), nullable=False
    )
