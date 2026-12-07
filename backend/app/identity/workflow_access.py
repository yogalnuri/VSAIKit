from collections.abc import Iterable
from typing import Annotated, Any, Literal
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.workflow_authorization import (
    WorkflowAuthorization, WorkflowPrincipal, require_knowledge, require_trace,
)
from app.domain.authorization import AccessContext, ResourceType, UserRole
from app.domain.execution_policy import WorkflowAccessError, execution_project, execution_trace_policy
from app.domain.knowledge import KnowledgeForbidden, KnowledgeNotFound, KnowledgeScope
from app.composition import knowledge_policy
from app.db.session import AsyncSessionLocal
from app.identity.api import current_user, require_execution_access
from app.identity.grants import authorize_resource
from app.identity.models import IdentityUser
from app.identity.tokens import decode_token


class IdentityWorkflowAccess:
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], token: str, owner_id: UUID,
        knowledge_scope: Literal["none", "global", "project"] | None = None,
        project_id: UUID | None = None,
    ):
        self._sessions = sessions
        self._token = token
        self._owner_id = owner_id
        self._knowledge_scope = knowledge_scope
        self.project_id = project_id

    @property
    def owner_id(self) -> UUID:
        return self._owner_id

    @property
    def knowledge_scope(self) -> Literal["none", "global", "project"] | None:
        return self._knowledge_scope

    def for_trace(self, trace: list[dict[str, Any]]) -> "IdentityWorkflowAccess":
        scope, _ = execution_trace_policy(trace)
        return IdentityWorkflowAccess(self._sessions, self._token, self._owner_id, scope, execution_project(trace))

    async def require(self, resources: Iterable[tuple[ResourceType, UUID]]) -> UserRole:
        async with self._sessions() as session:
            user: IdentityUser | None = None

            async def credentials() -> WorkflowPrincipal:
                nonlocal user
                try:
                    user = await current_user(session, self._token)
                    await require_execution_access(self._token, user)
                except HTTPException as exc:
                    raise WorkflowAccessError("Execution credentials are no longer valid") from exc
                return WorkflowPrincipal(user.id, UserRole(user.role))

            async def authorize(principal: WorkflowPrincipal, kind: ResourceType, item_id: UUID) -> bool:
                if user is None or principal.id != user.id:
                    raise WorkflowAccessError("Execution credentials do not match the owner")
                return await authorize_resource(session, user, kind, item_id)

            return await WorkflowAuthorization(self._owner_id, credentials, authorize).require(resources)

    async def require_knowledge(self) -> None:
        if self.project_id is not None:
            await self.require_project(self.project_id)
        else:
            await require_knowledge(self.require)

    async def require_project(self, project_id: UUID, agent_id: UUID | None = None) -> None:
        role = await self.require([(ResourceType.AGENT, agent_id)] if agent_id is not None else [])
        async with AsyncSessionLocal() as session:
            async def authorize(kind, item_id):
                await self.require([(kind, item_id)])
            try:
                await knowledge_policy(session).require(
                    AccessContext(self.owner_id, role), KnowledgeScope(project_id, agent_id), authorize,
                )
            except (KnowledgeForbidden, KnowledgeNotFound) as exc:
                raise WorkflowAccessError("Project knowledge access is not authorized") from exc

    async def require_trace(self, trace: list[dict[str, Any]]) -> None:
        if self._knowledge_scope == "project" and execution_project(trace) != self.project_id:
            raise WorkflowAccessError("Execution project knowledge policy changed")
        await require_trace(trace, self._knowledge_scope, self.require, self.require_project)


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
