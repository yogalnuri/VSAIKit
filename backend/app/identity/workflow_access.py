from collections.abc import Iterable
from typing import Annotated, Any
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.projects import ProjectForbidden, ProjectNotFound
from app.application.workflow_authorization import WorkflowAuthorization, WorkflowPrincipal
from app.composition import project_service
from app.domain.authorization import AccessContext, ResourceType, UserRole
from app.domain.execution_policy import WorkflowAccessError, execution_trace_resources
from app.db.session import AsyncSessionLocal
from app.identity.api import current_user, require_execution_access
from app.identity.grants import authorize_resource
from app.identity.models import IdentityUser
from app.identity.tokens import decode_token


class IdentityWorkflowAccess:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], token: str, owner_id: UUID):
        self._sessions = sessions
        self._token = token
        self._owner_id = owner_id

    @property
    def owner_id(self) -> UUID:
        return self._owner_id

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

    async def require_project(self, project_id: UUID, agent_id: UUID | None = None) -> None:
        role = await self.require([(ResourceType.AGENT, agent_id)] if agent_id is not None else [])
        async with AsyncSessionLocal() as session:
            async def authorize(kind, item_id):
                await self.require([(kind, item_id)])
            try:
                await project_service(session, authorize).get(AccessContext(self.owner_id, role), project_id)
            except (ProjectForbidden, ProjectNotFound) as exc:
                raise WorkflowAccessError("Project access is not authorized") from exc

    async def require_trace(self, trace: list[dict[str, Any]]) -> None:
        await self.require(execution_trace_resources(trace))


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
