"""SQL adapter for group resource grants in the separate identity database."""

from uuid import UUID

from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.grants import Membership
from app.domain.authorization import ResourceType
from app.identity.models import GroupMembership, IdentityGroup, IdentityUser, ResourceGrant


class SqlAlchemyGrantRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def memberships(self, user_id: UUID) -> list[Membership]:
        rows = (await self._session.scalars(select(GroupMembership).where(GroupMembership.user_id == user_id))).all()
        return [Membership(item.group_id, item.is_manager) for item in rows]

    async def resource_groups(self, kind: ResourceType, resource_id: UUID) -> frozenset[UUID]:
        return frozenset((await self._session.scalars(select(ResourceGrant.group_id).where(
            ResourceGrant.resource_type == kind.value, ResourceGrant.resource_id == resource_id,
            ResourceGrant.group_id.is_not(None),
        ))).all())

    async def resource_users(self, kind: ResourceType, resource_id: UUID) -> frozenset[UUID]:
        return frozenset((await self._session.scalars(select(ResourceGrant.user_id).where(
            ResourceGrant.resource_type == kind.value, ResourceGrant.resource_id == resource_id,
            ResourceGrant.user_id.is_not(None),
        ))).all())

    async def user_exists(self, user_id: UUID) -> bool:
        return await self._session.get(IdentityUser, user_id) is not None

    async def granted_resource_ids(
        self, kind: ResourceType, user_id: UUID, group_ids: frozenset[UUID]
    ) -> list[UUID]:
        target = ResourceGrant.user_id == user_id
        if group_ids:
            target = or_(target, ResourceGrant.group_id.in_(group_ids))
        return list((await self._session.scalars(select(ResourceGrant.resource_id).where(
            ResourceGrant.resource_type == kind.value, target
        ).distinct())).all())

    async def group_exists(self, group_id: UUID) -> bool:
        return await self._session.get(IdentityGroup, group_id) is not None

    async def group_access_level(self, group_id: UUID, kind: ResourceType, resource_id: UUID) -> str | None:
        return await self._session.scalar(select(ResourceGrant.access_level).where(
            ResourceGrant.group_id == group_id, ResourceGrant.resource_type == kind.value,
            ResourceGrant.resource_id == resource_id,
        ))

    async def add_grant(self, group_id: UUID, kind: ResourceType, resource_id: UUID, access_level: str) -> None:
        self._session.add(ResourceGrant(
            group_id=group_id, resource_type=kind.value, resource_id=resource_id, access_level=access_level,
        ))
        await self._session.flush()

    async def set_group_access_level(
        self, group_id: UUID, kind: ResourceType, resource_id: UUID, access_level: str
    ) -> None:
        await self._session.execute(update(ResourceGrant).where(
            ResourceGrant.group_id == group_id, ResourceGrant.resource_type == kind.value,
            ResourceGrant.resource_id == resource_id,
        ).values(access_level=access_level))
        await self._session.flush()

    async def access_levels(
        self, kind: ResourceType, resource_id: UUID, user_id: UUID, group_ids: frozenset[UUID]
    ) -> list[str]:
        target = ResourceGrant.user_id == user_id
        if group_ids:
            target = or_(target, ResourceGrant.group_id.in_(group_ids))
        return list((await self._session.scalars(select(ResourceGrant.access_level).where(
            ResourceGrant.resource_type == kind.value, ResourceGrant.resource_id == resource_id, target,
        ))).all())

    async def user_grant_exists(self, user_id: UUID, kind: ResourceType, resource_id: UUID) -> bool:
        return await self.user_access_level(user_id, kind, resource_id) is not None

    async def user_access_level(self, user_id: UUID, kind: ResourceType, resource_id: UUID) -> str | None:
        return await self._session.scalar(select(ResourceGrant.access_level).where(
            ResourceGrant.user_id == user_id, ResourceGrant.resource_type == kind.value,
            ResourceGrant.resource_id == resource_id,
        ))

    async def add_user_grant(
        self, user_id: UUID, kind: ResourceType, resource_id: UUID, access_level: str
    ) -> None:
        self._session.add(ResourceGrant(
            user_id=user_id, resource_type=kind.value, resource_id=resource_id, access_level=access_level,
        ))
        await self._session.flush()

    async def set_user_access_level(
        self, user_id: UUID, kind: ResourceType, resource_id: UUID, access_level: str
    ) -> None:
        await self._session.execute(update(ResourceGrant).where(
            ResourceGrant.user_id == user_id, ResourceGrant.resource_type == kind.value,
            ResourceGrant.resource_id == resource_id,
        ).values(access_level=access_level))
        await self._session.flush()

    async def remove_user_grant(self, user_id: UUID, kind: ResourceType, resource_id: UUID) -> None:
        await self._session.execute(delete(ResourceGrant).where(
            ResourceGrant.user_id == user_id, ResourceGrant.resource_type == kind.value,
            ResourceGrant.resource_id == resource_id,
        ))
        await self._session.flush()

    async def user_grant_ids(self, user_id: UUID, kind: ResourceType) -> list[UUID]:
        return list((await self._session.scalars(select(ResourceGrant.resource_id).where(
            ResourceGrant.user_id == user_id, ResourceGrant.resource_type == kind.value
        ))).all())

    async def remove_grants(self, kind: ResourceType, resource_id: UUID) -> None:
        await self._session.execute(delete(ResourceGrant).where(
            ResourceGrant.resource_type == kind.value, ResourceGrant.resource_id == resource_id,
        ))

    async def commit(self) -> None:
        await self._session.commit()
