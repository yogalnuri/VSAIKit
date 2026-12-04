from collections.abc import Iterable
from typing import Annotated, Any, Literal
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.authorization import ResourceType, UserRole
from app.identity.api import current_user, require_execution_access
from app.identity.grants import authorize_resource
from app.identity.tokens import decode_token


class WorkflowAccessError(Exception):
    pass


class IdentityWorkflowAccess:
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], token: str, owner_id: UUID,
        knowledge_scope: Literal["none", "global"] | None = None,
    ):
        self._sessions = sessions
        self._token = token
        self._owner_id = owner_id
        self._knowledge_scope = knowledge_scope

    @property
    def owner_id(self) -> UUID:
        return self._owner_id

    @property
    def knowledge_scope(self) -> Literal["none", "global"] | None:
        return self._knowledge_scope

    def for_trace(self, trace: list[dict[str, Any]]) -> "IdentityWorkflowAccess":
        scope, _ = execution_trace_policy(trace)
        return IdentityWorkflowAccess(self._sessions, self._token, self._owner_id, scope)

    async def require(self, resources: Iterable[tuple[ResourceType, UUID]]) -> UserRole:
        async with self._sessions() as session:
            try:
                user = await current_user(session, self._token)
                await require_execution_access(self._token, user)
            except HTTPException as exc:
                raise WorkflowAccessError("Execution credentials are no longer valid") from exc
            if user.id != self._owner_id:
                raise WorkflowAccessError("Execution credentials do not match the owner")
            for kind, resource_id in set(resources):
                if not await authorize_resource(session, user, kind, resource_id):
                    raise WorkflowAccessError("Execution resource is not authorized")
            return UserRole(user.role)

    async def require_knowledge(self) -> None:
        # El corpus no tiene aislamiento por usuario o grupo: denegar por defecto.
        if await self.require([]) != UserRole.ADMINISTRATOR:
            raise WorkflowAccessError("Global knowledge access is not authorized")

    async def require_trace(self, trace: list[dict[str, Any]]) -> None:
        scope, resources = execution_trace_policy(trace)
        if self._knowledge_scope is not None and scope != self._knowledge_scope:
            raise WorkflowAccessError("Execution knowledge policy changed")
        role = await self.require(resources)
        if scope == "global" and role != UserRole.ADMINISTRATOR:
            raise WorkflowAccessError("Global knowledge access is not authorized")


def execution_trace_policy(
    trace: list[dict[str, Any]],
) -> tuple[Literal["none", "global"], set[tuple[ResourceType, UUID]]]:
    # Los historiales anteriores al etiquetado pueden contener datos del corpus global.
    scope: Literal["none", "global"] = "global"
    resources: set[tuple[ResourceType, UUID]] = set()
    if not isinstance(trace, list):
        raise WorkflowAccessError("Invalid execution trace")
    if trace and isinstance(trace[0], dict) and trace[0].get("event") == "identity_access_policy":
        marker = trace[0]
        if type(marker.get("version")) is not int or marker["version"] != 1 or marker.get(
            "knowledge"
        ) not in ("none", "global"):
            raise WorkflowAccessError("Invalid execution policy")
        scope = marker["knowledge"]
    for event in trace:
        if not isinstance(event, dict):
            raise WorkflowAccessError("Invalid execution trace")
        if event.get("event") == "identity_resource_access":
            try:
                entries = event["resources"]
                if not isinstance(entries, list):
                    raise ValueError("Invalid resources")
                for entry in entries:
                    resources.add((ResourceType(entry["type"]), UUID(entry["id"])))
            except (KeyError, TypeError, ValueError, AttributeError) as exc:
                raise WorkflowAccessError("Invalid execution resource record") from exc
    return scope, resources


identity_bearer = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


async def strict_workflow_access(
    request: Request, token: Annotated[str, Depends(identity_bearer)]
) -> IdentityWorkflowAccess:
    sessions = getattr(request.app.state, "identity_sessions", None)
    if not callable(sessions):
        raise HTTPException(status_code=503, detail="Identity service unavailable")
    try:
        owner_id, _ = decode_token(token, "access")
        access = IdentityWorkflowAccess(sessions, token, owner_id)
        await access.require([])
    except (jwt.InvalidTokenError, WorkflowAccessError) as exc:
        raise HTTPException(status_code=401, detail="Invalid or unauthorized credentials") from exc
    return access


StrictAccess = Annotated[IdentityWorkflowAccess, Depends(strict_workflow_access)]


async def reject_identity_mode(request: Request) -> None:
    if hasattr(request.app.state, "identity_sessions"):
        raise HTTPException(status_code=503, detail="Legacy route unavailable in identity mode")


async def check_access(
    access: IdentityWorkflowAccess, resources: Iterable[tuple[ResourceType, UUID]] = ()
) -> UserRole:
    try:
        return await access.require(resources)
    except WorkflowAccessError as exc:
        raise HTTPException(status_code=403, detail="Operation not authorized") from exc


async def check_knowledge(access: IdentityWorkflowAccess) -> None:
    try:
        await access.require_knowledge()
    except WorkflowAccessError as exc:
        raise HTTPException(status_code=403, detail="Operation not authorized") from exc
