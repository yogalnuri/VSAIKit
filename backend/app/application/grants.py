"""Use cases for group-scoped resource grants."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.domain.authorization import (
    AccessContext, ResourceType, UserRole, can_assign_to_group, can_assign_to_user, can_modify_resource,
    can_view_resource,
)


class ResourceAccessError(Exception):
    pass


@dataclass(frozen=True)
class Principal:
    id: UUID
    role: UserRole
    active: bool


@dataclass(frozen=True)
class Membership:
    group_id: UUID
    is_manager: bool


class GrantRepository(Protocol):
    async def memberships(self, user_id: UUID) -> list[Membership]: ...
    async def resource_groups(self, kind: ResourceType, resource_id: UUID) -> frozenset[UUID]: ...
    async def resource_users(self, kind: ResourceType, resource_id: UUID) -> frozenset[UUID]: ...
    async def user_exists(self, user_id: UUID) -> bool: ...
    async def group_exists(self, group_id: UUID) -> bool: ...
    async def grant_exists(self, group_id: UUID, kind: ResourceType, resource_id: UUID) -> bool: ...
    async def add_grant(self, group_id: UUID, kind: ResourceType, resource_id: UUID) -> None: ...
    async def user_grant_exists(self, user_id: UUID, kind: ResourceType, resource_id: UUID) -> bool: ...
    async def add_user_grant(self, user_id: UUID, kind: ResourceType, resource_id: UUID) -> None: ...
    async def remove_user_grant(self, user_id: UUID, kind: ResourceType, resource_id: UUID) -> None: ...
    async def user_grant_ids(self, user_id: UUID, kind: ResourceType) -> list[UUID]: ...
    async def remove_grants(self, kind: ResourceType, resource_id: UUID) -> None: ...
    async def commit(self) -> None: ...


ResourceExists = Callable[[ResourceType, UUID], Awaitable[bool]]


class GrantService:
    def __init__(self, repository: GrantRepository):
        self._repository = repository

    async def context(self, actor: Principal) -> AccessContext:
        if not actor.active:
            raise ResourceAccessError("User is inactive")
        memberships = await self._repository.memberships(actor.id)
        return AccessContext(
            actor.id, actor.role,
            frozenset(item.group_id for item in memberships),
            frozenset(item.group_id for item in memberships if item.is_manager),
        )

    async def authorize(self, actor: Principal, kind: ResourceType, item_id: UUID, *, modify: bool = False) -> bool:
        context = await self.context(actor)
        groups = await self._repository.resource_groups(kind, item_id)
        users = await self._repository.resource_users(kind, item_id)
        if modify:
            return can_modify_resource(context, groups)
        return can_view_resource(context, groups, users)

    async def granted_ids(self, actor: Principal, kind: ResourceType) -> list[UUID]:
        context = await self.context(actor)
        return await self._repository.granted_resource_ids(kind, actor.id, context.group_ids)

    async def grant(
        self, actor: Principal, group_id: UUID, kind: ResourceType, item_id: UUID,
        resource_exists: ResourceExists,
    ) -> None:
        if not await self._repository.group_exists(group_id):
            raise ResourceAccessError("Group does not exist")
        context = await self.context(actor)
        groups = await self._repository.resource_groups(kind, item_id)
        users = await self._repository.resource_users(kind, item_id)
        if not can_assign_to_group(context, group_id, groups, users):
            raise ResourceAccessError("Resource assignment is not authorized")
        if not await resource_exists(kind, item_id):
            raise ResourceAccessError("Resource does not exist")
        if not await self._repository.grant_exists(group_id, kind, item_id):
            await self._repository.add_grant(group_id, kind, item_id)

    async def grant_user(
        self, actor: Principal, user_id: UUID, kind: ResourceType, item_id: UUID,
        resource_exists: ResourceExists,
    ) -> None:
        await self._check_user_assignment(actor, user_id, kind, item_id)
        if not await resource_exists(kind, item_id):
            raise ResourceAccessError("Resource does not exist")
        if not await self._repository.user_grant_exists(user_id, kind, item_id):
            await self._repository.add_user_grant(user_id, kind, item_id)

    async def revoke_user(self, actor: Principal, user_id: UUID, kind: ResourceType, item_id: UUID) -> None:
        await self._check_user_assignment(actor, user_id, kind, item_id)
        await self._repository.remove_user_grant(user_id, kind, item_id)

    async def list_user_grants(self, actor: Principal, user_id: UUID, kind: ResourceType) -> list[UUID]:
        if not await self._repository.user_exists(user_id):
            raise ResourceAccessError("User does not exist")
        return await self._repository.user_grant_ids(user_id, kind)

    async def resource_assignments(
        self, actor: Principal, kind: ResourceType, item_id: UUID
    ) -> tuple[frozenset[UUID], frozenset[UUID]]:
        if not await self.authorize(actor, kind, item_id):
            raise ResourceAccessError("Resource is not visible")
        groups = await self._repository.resource_groups(kind, item_id)
        users = await self._repository.resource_users(kind, item_id)
        return groups, users

    async def _check_user_assignment(
        self, actor: Principal, user_id: UUID, kind: ResourceType, item_id: UUID
    ) -> None:
        if not await self._repository.user_exists(user_id):
            raise ResourceAccessError("User does not exist")
        if kind != ResourceType.PROJECT:
            raise ResourceAccessError("Users can only be assigned to projects")
        context = await self.context(actor)
        groups = await self._repository.resource_groups(kind, item_id)
        users = await self._repository.resource_users(kind, item_id)
        if not can_assign_to_user(context, groups, users):
            raise ResourceAccessError("Resource assignment is not authorized")

    async def remove_resource_grants(self, kind: ResourceType, item_id: UUID) -> None:
        await self._repository.remove_grants(kind, item_id)
        await self._repository.commit()
