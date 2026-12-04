from dataclasses import dataclass
from collections.abc import Iterable
from enum import StrEnum
from typing import Protocol
from uuid import UUID


class UserRole(StrEnum):
    ADMINISTRATOR = "administrator"
    MANAGER = "manager"
    DEVELOPER = "developer"


class ResourceType(StrEnum):
    AGENT = "agent"
    PROMPT = "prompt"
    MODEL = "model"
    SKILL = "skill"
    MCP = "mcp"


class WorkflowAccess(Protocol):
    async def require(self, resources: Iterable[tuple[ResourceType, UUID]]) -> UserRole: ...


@dataclass(frozen=True)
class AccessContext:
    user_id: UUID
    role: UserRole
    group_ids: frozenset[UUID] = frozenset()
    managed_group_ids: frozenset[UUID] = frozenset()


def can_manage_accounts_or_groups(actor: AccessContext) -> bool:
    return actor.role == UserRole.ADMINISTRATOR


def can_manage_membership(
    actor: AccessContext, group_id: UUID, target_role: UserRole
) -> bool:
    if actor.role == UserRole.ADMINISTRATOR:
        return True
    return (
        actor.role == UserRole.MANAGER
        and group_id in actor.managed_group_ids
        and target_role == UserRole.DEVELOPER
    )


def can_view_resource(actor: AccessContext, resource_groups: frozenset[UUID]) -> bool:
    if actor.role == UserRole.ADMINISTRATOR:
        return True
    return actor.role in (UserRole.MANAGER, UserRole.DEVELOPER) and bool(
        actor.group_ids & resource_groups
    )


def can_modify_resource(actor: AccessContext, resource_groups: frozenset[UUID]) -> bool:
    if actor.role == UserRole.ADMINISTRATOR:
        return True
    return (
        actor.role == UserRole.MANAGER
        and bool(resource_groups)
        and resource_groups <= actor.managed_group_ids
    )


def can_assign_resource(
    actor: AccessContext, group_id: UUID, resource_groups: frozenset[UUID]
) -> bool:
    if actor.role == UserRole.ADMINISTRATOR:
        return True
    return (
        actor.role == UserRole.MANAGER
        and group_id in actor.managed_group_ids
        and bool(actor.group_ids & resource_groups)
    )


def can_access_execution(actor: AccessContext, owner_id: UUID) -> bool:
    return actor.user_id == owner_id
