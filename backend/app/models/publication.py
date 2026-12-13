"""Publication metadata is separate from the stable runtime resource rows."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PublicationState(Base):
    __tablename__ = "publication_states"
    __table_args__ = (UniqueConstraint("kind", "resource_id", name="uq_publication_resource"),)

    kind: Mapped[str] = mapped_column(String(30))
    resource_id: Mapped[UUID] = mapped_column()
    published_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    draft_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    draft_revision: Mapped[int | None] = mapped_column(Integer, nullable=True)
    draft_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)


class PublishedSnapshot(Base):
    __tablename__ = "published_snapshots"
    __table_args__ = (UniqueConstraint("kind", "resource_id", "version", name="uq_published_snapshot"),)

    kind: Mapped[str] = mapped_column(String(30))
    resource_id: Mapped[UUID] = mapped_column()
    version: Mapped[int] = mapped_column(Integer)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
