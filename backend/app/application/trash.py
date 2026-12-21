"""Use cases for browsing and restoring resources in the retention window."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID

from app.domain.authorization import UserRole
from app.domain.resource_lifecycle import require_restorable

TrashKind = Literal["agents", "prompts", "skills"]


@dataclass(frozen=True)
class TrashItem:
    id: UUID
    kind: TrashKind
    name: str
    deleted_at: datetime


@dataclass(frozen=True)
class LockedTrashResource:
    deleted_at: datetime | None


@dataclass(frozen=True)
class BlockedTrashItem:
    id: UUID
    name: str
    reason: str


@dataclass(frozen=True)
class TrashEmptyResult:
    deleted: list[UUID]
    blocked: list[BlockedTrashItem]


class TrashForbidden(Exception):
    pass


class TrashNotFound(Exception):
    pass


class TrashConflict(Exception):
    pass


class TrashRepository(Protocol):
    async def all(self) -> list[TrashItem]: ...
    async def lock(self, kind: TrashKind, item_id: UUID) -> LockedTrashResource | None: ...
    async def restore(self, kind: TrashKind, item_id: UUID) -> None: ...
    async def empty(self, kind: TrashKind) -> TrashEmptyResult: ...
    async def commit(self) -> None: ...


class TrashService:
    def __init__(self, repository: TrashRepository, now: Callable[[], datetime]):
        self._repository = repository
        self._now = now

    @staticmethod
    def _authorize(role: UserRole) -> None:
        if role != UserRole.ADMINISTRATOR:
            raise TrashForbidden("Administrator required")

    async def list(self, role: UserRole) -> list[TrashItem]:
        self._authorize(role)
        return await self._repository.all()

    async def empty(self, role: UserRole, kind: TrashKind) -> TrashEmptyResult:
        self._authorize(role)
        result = await self._repository.empty(kind)
        await self._repository.commit()
        return result

    async def restore(self, role: UserRole, kind: TrashKind, item_id: UUID) -> None:
        self._authorize(role)
        item = await self._repository.lock(kind, item_id)
        if item is None:
            raise TrashNotFound("Resource not found")
        require_restorable(item.deleted_at, self._now())
        await self._repository.restore(kind, item_id)
        await self._repository.commit()
