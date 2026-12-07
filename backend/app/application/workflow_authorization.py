"""Revalidation policy for execution credentials, scopes and trace provenance."""

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from app.domain.authorization import ResourceType, UserRole
from app.domain.execution_policy import WorkflowAccessError, execution_trace_policy


@dataclass(frozen=True)
class WorkflowPrincipal:
    id: UUID
    role: UserRole


class WorkflowAuthorization:
    def __init__(
        self, owner_id: UUID,
        credentials: Callable[[], Awaitable[WorkflowPrincipal]],
        authorize: Callable[[WorkflowPrincipal, ResourceType, UUID], Awaitable[bool]],
        knowledge_scope: Literal["none", "global"] | None = None,
    ):
        self.owner_id = owner_id
        self.knowledge_scope = knowledge_scope
        self._credentials, self._authorize = credentials, authorize

    def for_trace(self, trace: list[dict[str, Any]]) -> "WorkflowAuthorization":
        scope, _ = execution_trace_policy(trace)
        return WorkflowAuthorization(self.owner_id, self._credentials, self._authorize, scope)

    async def require(self, resources: Iterable[tuple[ResourceType, UUID]]) -> UserRole:
        user = await self._credentials()
        if user.id != self.owner_id:
            raise WorkflowAccessError("Execution credentials do not match the owner")
        for kind, resource_id in set(resources):
            if not await self._authorize(user, kind, resource_id):
                raise WorkflowAccessError("Execution resource is not authorized")
        return user.role

    async def require_knowledge(self) -> None:
        await require_knowledge(self.require)

    async def require_trace(self, trace: list[dict[str, Any]]) -> None:
        await require_trace(trace, self.knowledge_scope, self.require)


async def require_knowledge(
    require: Callable[[Iterable[tuple[ResourceType, UUID]]], Awaitable[UserRole]],
) -> None:
    if await require([]) != UserRole.ADMINISTRATOR:
        raise WorkflowAccessError("Global knowledge access is not authorized")


async def require_trace(
    trace: list[dict[str, Any]], knowledge_scope: Literal["none", "global", "project"] | None,
    require: Callable[[Iterable[tuple[ResourceType, UUID]]], Awaitable[UserRole]],
    project_access: Callable[[UUID], Awaitable[None]] | None = None,
) -> None:
    scope, resources = execution_trace_policy(trace)
    if knowledge_scope is not None and scope != knowledge_scope:
        raise WorkflowAccessError("Execution knowledge policy changed")
    role = await require(resources)
    if scope == "global" and role != UserRole.ADMINISTRATOR:
        raise WorkflowAccessError("Global knowledge access is not authorized")
    if scope == "project":
        if project_access is None:
            raise WorkflowAccessError("Project knowledge authorization is unavailable")
        await project_access(UUID(trace[0]["project_id"]))


def require_execution_scope(allowed: bool) -> None:
    if not allowed:
        raise WorkflowAccessError("Execution is not allowed")
