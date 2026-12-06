"""SQL adapter for group resource grants in the separate identity database."""

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.grants import Membership
from app.domain.authorization import ResourceType
from app.identity.models import GroupMembership, IdentityGroup, ResourceGrant


class SqlAlchemyGrantRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def memberships(self, user_id: UUID) -> list[Membership]:
        rows = (await self._session.scalars(select(GroupMembership).where(GroupMembership.user_id == user_id))).all()
        return [Membership(item.group_id, item.is_manager) for item in rows]

    async def resource_groups(self, kind: ResourceType, resource_id: UUID) -> frozenset[UUID]:
        return frozenset((await self._session.scalars(select(ResourceGrant.group_id).where(
            ResourceGrant.resource_type == kind.value, ResourceGrant.resource_id == resource_id
        ))).all())

    async def group_exists(self, group_id: UUID) -> bool:
        return await self._session.get(IdentityGroup, group_id) is not None

    async def grant_exists(self, group_id: UUID, kind: ResourceType, resource_id: UUID) -> bool:
        return await self._session.scalar(select(ResourceGrant.id).where(
            ResourceGrant.group_id == group_id, ResourceGrant.resource_type == kind.value,
            ResourceGrant.resource_id == resource_id,
        )) is not None

    async def add_grant(self, group_id: UUID, kind: ResourceType, resource_id: UUID) -> None:
        self._session.add(ResourceGrant(group_id=group_id, resource_type=kind.value, resource_id=resource_id))
        await self._session.flush()

    async def remove_grants(self, kind: ResourceType, resource_id: UUID) -> None:
        await self._session.execute(delete(ResourceGrant).where(
            ResourceGrant.resource_type == kind.value, ResourceGrant.resource_id == resource_id,
        ))

    async def commit(self) -> None:
        await self._session.commit()
