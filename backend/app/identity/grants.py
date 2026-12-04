from collections.abc import Awaitable, Callable
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.authorization import (
    AccessContext, ResourceType, UserRole, can_assign_resource, can_modify_resource, can_view_resource,
)
from app.identity.models import GroupMembership, IdentityGroup, IdentityUser, ResourceGrant


class ResourceAccessError(Exception):
    pass


async def access_context(session: AsyncSession, user: IdentityUser) -> AccessContext:
    if not user.is_active:
        raise ResourceAccessError("User is inactive")
    memberships = (await session.scalars(
        select(GroupMembership).where(GroupMembership.user_id == user.id)
    )).all()
    return AccessContext(
        user.id, UserRole(user.role),
        frozenset(item.group_id for item in memberships),
        frozenset(item.group_id for item in memberships if item.is_manager),
    )


async def resource_groups(
    session: AsyncSession, resource_type: ResourceType, resource_id: UUID
) -> frozenset[UUID]:
    return frozenset((await session.scalars(select(ResourceGrant.group_id).where(
        ResourceGrant.resource_type == resource_type.value, ResourceGrant.resource_id == resource_id
    ))).all())


async def authorize_resource(
    session: AsyncSession, actor: IdentityUser, resource_type: ResourceType,
    resource_id: UUID, *, modify: bool = False,
) -> bool:
    context = await access_context(session, actor)
    groups = await resource_groups(session, resource_type, resource_id)
    return can_modify_resource(context, groups) if modify else can_view_resource(context, groups)


async def grant_resource(
    session: AsyncSession, actor: IdentityUser, group_id: UUID, resource_type: ResourceType,
    resource_id: UUID, resource_exists: Callable[[ResourceType, UUID], Awaitable[bool]],
) -> None:
    group = await session.get(IdentityGroup, group_id)
    if group is None:
        raise ResourceAccessError("Group does not exist")
    context = await access_context(session, actor)
    groups = await resource_groups(session, resource_type, resource_id)
    if not can_assign_resource(context, group_id, groups):
        raise ResourceAccessError("Resource assignment is not authorized")
    if not await resource_exists(resource_type, resource_id):
        raise ResourceAccessError("Resource does not exist")
    existing = await session.scalar(select(ResourceGrant.id).where(
        ResourceGrant.group_id == group_id, ResourceGrant.resource_type == resource_type.value,
        ResourceGrant.resource_id == resource_id,
    ))
    if existing is None:
        session.add(ResourceGrant(
            group_id=group_id, resource_type=resource_type.value, resource_id=resource_id,
        ))
        await session.flush()


async def remove_resource_grants(
    session: AsyncSession, resource_type: ResourceType, resource_id: UUID
) -> None:
    await session.execute(delete(ResourceGrant).where(
        ResourceGrant.resource_type == resource_type.value,
        ResourceGrant.resource_id == resource_id,
    ))
    await session.commit()
