"""Soft deletion and retention policies for configurable resources."""

from datetime import datetime, timedelta

RETENTION = timedelta(days=15)


def trash_timestamp(deleted_at: datetime | None, now: datetime) -> datetime:
    return deleted_at if deleted_at is not None else now


def require_restorable(deleted_at: datetime | None, now: datetime) -> None:
    if deleted_at is None or deleted_at <= now - RETENTION:
        raise ValueError("El recurso ya no se puede restaurar.")
