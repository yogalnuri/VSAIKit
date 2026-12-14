import uuid
from typing import Any

from sqlalchemy import Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.core.config import settings


class ExecutionRun(Base):
    __tablename__ = "execution_runs"

    # The offline cutover removes the legacy cross-database user reference.
    user_id: Mapped[uuid.UUID] = (
        mapped_column() if settings.IDENTITY_ENABLED else mapped_column(ForeignKey("users.id"))
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True
    )
    input_ticket: Mapped[str] = mapped_column(Text)
    workflow_type: Mapped[str] = mapped_column(String(50), default="auto")
    status: Mapped[str] = mapped_column(String(30), default="running")
    trace_json: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    final_output_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
