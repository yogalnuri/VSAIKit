from typing import Any

from sqlalchemy import Boolean, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class MCPServerConfig(Base):
    __tablename__ = "mcp_server_configs"

    name: Mapped[str] = mapped_column(String(100), unique=True)
    transport_type: Mapped[str] = mapped_column(String(20))
    command_or_url: Mapped[str] = mapped_column(String(500))
    args_json: Mapped[list[str]] = mapped_column(JSONB, default=list)
    env_vars_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    enabled_tools_json: Mapped[list[str]] = mapped_column(JSONB, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
