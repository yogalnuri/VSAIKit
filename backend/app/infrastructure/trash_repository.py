"""SQL-backed trash lookup and restoration."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.trash import LockedTrashResource, TrashConflict, TrashItem, TrashKind
from app.models import AgentConfig, PromptTemplate, SkillPackage

MODELS = {"agents": AgentConfig, "prompts": PromptTemplate, "skills": SkillPackage}


class SqlAlchemyTrashRepository:
    def __init__(self, session: AsyncSession):
        self._session = session
        self._locked = {}

    @staticmethod
    def _item(kind: TrashKind, item) -> TrashItem:
        name = item.slug if isinstance(item, PromptTemplate) else item.name
        if item.deleted_at is None:
            raise RuntimeError("Recent trash resource has no deletion timestamp")
        return TrashItem(item.id, kind, name, item.deleted_at)

    async def recent(self, cutoff: datetime) -> list[TrashItem]:
        result = []
        for kind, model in MODELS.items():
            rows = (await self._session.scalars(select(model).where(model.deleted_at > cutoff))).all()
            result.extend(self._item(kind, row) for row in rows)
        return result

    async def lock(self, kind: TrashKind, item_id: UUID) -> LockedTrashResource | None:
        item = await self._session.get(MODELS[kind], item_id, with_for_update=True)
        if item is None:
            return None
        self._locked[(kind, item_id)] = item
        return LockedTrashResource(item.deleted_at)

    async def restore(self, kind: TrashKind, item_id: UUID) -> None:
        self._locked[(kind, item_id)].deleted_at = None

    async def commit(self) -> None:
        try:
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise TrashConflict("Resource conflicts with existing data or is still referenced") from exc
