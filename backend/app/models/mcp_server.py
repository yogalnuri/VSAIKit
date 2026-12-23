from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class MCPServerConfig(Base):
    __tablename__ = "mcp_server_configs"
    is_draft: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")

    name: Mapped[str] = mapped_column(String(1024), unique=True)
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    deployment_type: Mapped[str] = mapped_column(String(20), default="local", server_default="local")
    registry_id: Mapped[UUID | None] = mapped_column(ForeignKey("mcp_registry_entries.id", ondelete="RESTRICT"), nullable=True)
    transport_type: Mapped[str] = mapped_column(String(20))
    command_or_url: Mapped[str] = mapped_column(String(2048))
    install_command: Mapped[str] = mapped_column(String(2048), default="", server_default="")
    args_json: Mapped[list[str]] = mapped_column(JSONB, default=list)
    env_vars_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    enabled_tools_json: Mapped[list[str]] = mapped_column(JSONB, default=list)
    discovered_tools_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    headers_json: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict, server_default="{}")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class MCPRegistryServer(Base):
    __tablename__ = "mcp_registry_entries"

    registry_name: Mapped[str] = mapped_column(String(200), unique=True)
    title: Mapped[str] = mapped_column(String(1024))
    description: Mapped[str] = mapped_column(Text)
    version: Mapped[str] = mapped_column(String(255))
    packages: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    remotes: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True)


class MCPRegistryCatalog(Base):
    __tablename__ = "mcp_registry_catalogs"

    source: Mapped[str] = mapped_column(String(30), unique=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
