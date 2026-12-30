"""In-memory activity log: keeps the most recent events and is lost on restart."""

import threading
from collections import deque
from datetime import datetime, timezone

from app.application.activity import ActivityEvent


class MemoryActivityLog:
    def __init__(self, max_events: int = 500):
        self._events: deque[ActivityEvent] = deque(maxlen=max_events)
        self._lock = threading.Lock()

    def record(self, action: str, detail: str, source_name: str | None = None) -> None:
        event = ActivityEvent(datetime.now(timezone.utc), action, detail, source_name)
        with self._lock:
            self._events.append(event)

    def recent(self, limit: int) -> list[ActivityEvent]:
        with self._lock:
            return list(self._events)[-limit:][::-1]
