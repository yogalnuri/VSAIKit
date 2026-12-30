"""Activity log port: what happened in this RAG (ingest, search, reindex). Read-only from the outside."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class ActivityEvent:
    occurred_at: datetime
    action: str
    detail: str
    source_name: str | None = None


class ActivityLog(Protocol):
    def record(self, action: str, detail: str, source_name: str | None = None) -> None: ...

    def recent(self, limit: int) -> list[ActivityEvent]: ...


class NullActivityLog:
    def record(self, action: str, detail: str, source_name: str | None = None) -> None:
        return None

    def recent(self, limit: int) -> list[ActivityEvent]:
        return []
