import uuid
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.resource_lifecycle import ResourceLifecycle


class PromptTemplate(ResourceLifecycle, Base):
    __tablename__ = "prompt_templates"
    __table_args__ = (UniqueConstraint("slug", "version", name="uq_prompt_slug_version"),)

    slug: Mapped[str] = mapped_column(String(100), index=True)
    prompt_type: Mapped[str] = mapped_column(String(10), default="user", server_default="user")
    version: Mapped[int] = mapped_column(Integer, default=1)
    system_prompt: Mapped[str] = mapped_column(Text)
    user_prompt_template: Mapped[str] = mapped_column(Text)
    output_schema_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    name: Mapped[str] = mapped_column(String(100), default="", server_default="")
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    tools: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    variables: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    prompt_sections: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict, server_default="{}")


class PromptVersion(Base):
    __tablename__ = "prompt_versions"
    __table_args__ = (
        UniqueConstraint("prompt_id", "version", name="uq_prompt_version"),
        UniqueConstraint("slug", "version", name="uq_prompt_history_slug_version"),
        CheckConstraint("version >= 1", name="ck_prompt_version_positive"),
        CheckConstraint(
            "source_version IS NULL OR (source_version >= 1 AND source_version < version)",
            name="ck_prompt_version_source",
        ),
    )

    prompt_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("prompt_templates.id", ondelete="CASCADE"))
    slug: Mapped[str] = mapped_column(String(100))
    version: Mapped[int] = mapped_column(Integer)
    source_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
