"""Compatibility facade for identity resource grant use cases."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.application.grants import Principal, ResourceAccessError as ResourceAccessError, ResourceExists
from app.composition import grant_service
from app.domain.authorization import AccessContext, ResourceType as ResourceType, UserRole
from app.identity.models import IdentityUser
from app.infrastructure.grant_repository import SqlAlchemyGrantRepository


def _principal(user: IdentityUser) -> Principal:
    return Principal(user.id, UserRole(user.role), user.is_active)


async def access_context(session: AsyncSession, user: IdentityUser) -> AccessContext:
    return await grant_service(session).context(_principal(user))


async def resource_groups(
    session: AsyncSession, resource_type: ResourceType, resource_id: UUID
) -> frozenset[UUID]:
    return await SqlAlchemyGrantRepository(session).resource_groups(resource_type, resource_id)


async def authorize_resource(
    session: AsyncSession, actor: IdentityUser, resource_type: ResourceType,
    resource_id: UUID, *, modify: bool = False,
) -> bool:
    return await grant_service(session).authorize(_principal(actor), resource_type, resource_id, modify=modify)


async def grant_resource(
    session: AsyncSession, actor: IdentityUser, group_id: UUID, resource_type: ResourceType,
    resource_id: UUID, resource_exists: ResourceExists,
) -> None:
    await grant_service(session).grant(_principal(actor), group_id, resource_type, resource_id, resource_exists)


async def remove_resource_grants(
    session: AsyncSession, resource_type: ResourceType, resource_id: UUID
) -> None:
    await grant_service(session).remove_resource_grants(resource_type, resource_id)
