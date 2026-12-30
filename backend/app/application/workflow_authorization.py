"""Revalidation policy for execution credentials, scopes and trace provenance."""

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.domain.authorization import ResourceType, UserRole
from app.domain.execution_policy import WorkflowAccessError, execution_trace_resources


@dataclass(frozen=True)
class WorkflowPrincipal:
    id: UUID
    role: UserRole


class WorkflowAuthorization:
    def __init__(
        self, owner_id: UUID,
        credentials: Callable[[], Awaitable[WorkflowPrincipal]],
        authorize: Callable[[WorkflowPrincipal, ResourceType, UUID], Awaitable[bool]],
    ):
        self.owner_id = owner_id
        self._credentials, self._authorize = credentials, authorize

    async def require(self, resources: Iterable[tuple[ResourceType, UUID]]) -> UserRole:
        user = await self._credentials()
        if user.id != self.owner_id:
            raise WorkflowAccessError("Execution credentials do not match the owner")
        for kind, resource_id in set(resources):
            if not await self._authorize(user, kind, resource_id):
                raise WorkflowAccessError("Execution resource is not authorized")
        return user.role

    async def require_trace(self, trace: list[dict[str, Any]]) -> None:
        await self.require(execution_trace_resources(trace))


def require_execution_scope(allowed: bool) -> None:
    if not allowed:
        raise WorkflowAccessError("Execution is not allowed")
