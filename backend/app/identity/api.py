from datetime import datetime, timezone
from collections.abc import Awaitable, Callable
from json import JSONDecodeError
from typing import Annotated, Literal
import logging
from uuid import UUID

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.authorization import UserRole
from app.application.bootstrap import IDENTITY_AUTH_LOCK as IDENTITY_AUTH_LOCK
from app.application.identity_management import (
    IdentityAccount, IdentityError, is_password_expired, require_admin as require_admin_policy,
    require_unexpired_password,
)
from app.application.workflow_authorization import require_execution_scope
from app.application.invitations import InvitationConfigurationError, InvitationUnconfirmedError
from app.domain.execution_policy import WorkflowAccessError
from app.domain.identity_token import SESSION_MINUTES_MAX, SESSION_MINUTES_MIN
from app.application.sso import SsoProviderError
from app.composition import identity_management, invitation_service, sso_gateway, sso_repository
from app.db.seed import DEMO_EMAIL
from app.identity.accounts import (
    PASSWORD_MAX_AGE_DAYS, AccountError, activate, change_password, create_account,
    issue_activation, normalize_email, verify_credentials,
)
from app.identity.grants import (
    ResourceAccessError, ResourceType, grant_resource, grant_user_resource, resource_assignments,
    revoke_user_resource, user_resource_ids,
)
from app.identity.invitation_delivery import InvitationDelivery, InvitationDeliveryError
from app.identity.models import IdentityGroup, IdentityUser
from app.identity.tokens import create_token, decode_token, execution_allowed, password_authentication
from app.domain.publication import PublicationConflict

class IdentityRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        handler = super().get_route_handler()

        async def safe_handler(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError:
                return JSONResponse(
                    status_code=422, content={"detail": "Invalid request data"},
                    headers={"Cache-Control": "no-store"},
                )
            except PublicationConflict as exc:
                return JSONResponse(status_code=409, content={"detail": str(exc)},
                                    headers={"Cache-Control": "no-store"})

        return safe_handler


router = APIRouter(route_class=IdentityRoute)
oauth2 = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


async def identity_session(request: Request):
    async with request.app.state.identity_sessions() as session:
        yield session


Session = Annotated[AsyncSession, Depends(identity_session)]
Token = Annotated[str, Depends(oauth2)]
logger = logging.getLogger(__name__)


def _account(user: IdentityUser) -> IdentityAccount:
    return IdentityAccount(user.id, user.email, user.full_name, UserRole(user.role), user.is_active,
                           user.password_hash, user.password_changed_at, user.token_version,
                           user.session_minutes)


async def _configured_sso_providers(session: AsyncSession) -> list:
    from app.infrastructure.identity_providers import configured_providers
    try:
        return list((await configured_providers(session, sso_gateway().providers())).values())
    except SsoProviderError:
        logger.error("SSO provider configuration is invalid; external providers omitted from user list")
        return []


def _identity_error(exc: IdentityError) -> HTTPException:
    code = {"unauthorized": 401, "password_expired": 403, "forbidden": 403, "not_found": 404,
            "conflict": 409, "invalid": 422, "unavailable": 503}[exc.code]
    return HTTPException(status_code=code, detail=str(exc))


def _invitation_error(exc: InvitationDeliveryError) -> HTTPException:
    if isinstance(exc, InvitationConfigurationError):
        return HTTPException(
            status_code=503,
            detail="El servicio de invitaciones no está configurado. No se ha modificado la cuenta.",
        )
    return HTTPException(
        status_code=503,
        detail="Cuenta guardada; entrega no confirmada. Reenvía la invitación desde la lista de usuarios.",
    )


async def token_user(session: AsyncSession, token: str, purpose: str) -> IdentityUser:
    unauthorized = HTTPException(status_code=401, detail="Invalid or expired credentials")
    try:
        user_id, version = decode_token(token, purpose)
    except jwt.InvalidTokenError as exc:
        raise unauthorized from exc
    service, repository = identity_management(session)
    try:
        await service.token_user(user_id, version)
    except IdentityError as exc:
        raise _identity_error(exc) from exc
    return repository.loaded_user(user_id)


async def current_user(session: Session, token: Token) -> IdentityUser:
    user = await token_user(session, token, "access")
    try:
        if password_authentication(token):
            require_unexpired_password(_account(user), datetime.now(timezone.utc))
    except IdentityError as exc:
        raise _identity_error(exc) from exc
    return user


CurrentUser = Annotated[IdentityUser, Depends(current_user)]


async def require_execution_access(token: Token, actor: CurrentUser) -> IdentityUser:
    try:
        allowed = execution_allowed(token)
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired credentials") from exc
    try:
        require_execution_scope(allowed)
    except WorkflowAccessError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return actor


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=1024)
    scope: Literal["configuration", "execution"] = "execution"


class LoginResult(BaseModel):
    access_token: str | None = None
    token_type: str = "bearer"
    password_change_required: bool = False
    change_token: str | None = None
    scope: Literal["configuration", "execution"]


class ActivationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=1024)
    email: str = Field(min_length=1, max_length=255)


class IdentifyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=1, max_length=255)


class InitialAdministratorInput(IdentifyInput):
    password: str = Field(min_length=1, max_length=1024)


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=1, max_length=1024)


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=1, max_length=255)
    full_name: str | None = Field(default=None, max_length=255)
    role: UserRole


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    email: str
    full_name: str | None
    role: UserRole
    is_active: bool
    session_minutes: int | None = None


class ExternalProviderRead(BaseModel):
    id: str
    name: str


class UserListItem(UserRead):
    external_providers: list[ExternalProviderRead]


class NewAccount(BaseModel):
    user: UserRead


def invitation_delivery(request: Request) -> InvitationDelivery:
    return request.app.state.invitation_delivery


Delivery = Annotated[InvitationDelivery, Depends(invitation_delivery)]


def require_invitation_configuration(delivery: InvitationDelivery) -> None:
    try:
        delivery.validate_configuration()
    except InvitationDeliveryError as exc:
        raise HTTPException(
            status_code=503,
            detail="El servicio de invitaciones no está configurado. No se ha modificado la cuenta.",
        ) from exc


async def deliver_invitation(delivery: InvitationDelivery, email: str, token: str) -> None:
    try:
        await delivery.send(email, token)
    except InvitationDeliveryError as exc:
        raise HTTPException(
            status_code=503,
            detail="Cuenta guardada; entrega no confirmada. Reenvía la invitación desde la lista de usuarios.",
        ) from exc


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str | None = Field(default=None, min_length=1, max_length=255)
    full_name: str | None = Field(default=None, max_length=255)
    role: UserRole | None = None
    is_active: bool | None = None
    session_minutes: int | None = Field(default=None, ge=SESSION_MINUTES_MIN, le=SESSION_MINUTES_MAX)

    @model_validator(mode="after")
    def reject_nulls(self):
        for field in self.model_fields_set - {"full_name", "session_minutes"}:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class GroupCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)


class GroupUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def reject_null_name(self):
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("name cannot be null")
        return self


class GroupRead(GroupCreate):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    can_manage: bool


class MembershipInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_manager: bool = False


class GroupMemberRead(UserRead):
    is_manager: bool


class GrantRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    resource_type: ResourceType
    resource_id: UUID


class ResourceAssignmentsRead(BaseModel):
    group_ids: list[UUID]
    user_ids: list[UUID]


def require_admin(actor: IdentityUser) -> None:
    try:
        require_admin_policy(UserRole(actor.role))
    except IdentityError as exc:
        raise _identity_error(exc) from exc


async def require_group_manager(session: AsyncSession, actor: IdentityUser, group_id: UUID) -> None:
    try:
        await identity_management(session)[0].require_manager(_account(actor), group_id)
    except IdentityError as exc:
        raise _identity_error(exc) from exc


async def require_user(session: AsyncSession, user_id: UUID) -> IdentityUser:
    service, repository = identity_management(session)
    try:
        await service.require_user(user_id)
    except IdentityError as exc:
        raise _identity_error(exc) from exc
    return repository.loaded_user(user_id)


async def require_group(session: AsyncSession, group_id: UUID) -> IdentityGroup:
    service, repository = identity_management(session)
    try:
        await service.require_group(group_id)
    except IdentityError as exc:
        raise _identity_error(exc) from exc
    return repository.loaded_group(group_id)


async def protect_last_administrator(
    session: AsyncSession, user: IdentityUser, next_role: str, next_active: bool
) -> None:
    service, _ = identity_management(session)
    try:
        await service.require_user(user.id)
        await service.protect_last_administrator(user.id, next_role, next_active)
    except IdentityError as exc:
        raise _identity_error(exc) from exc


@router.post(
    "/auth/login",
    response_model=LoginResult,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {
                    "schema": Credentials.model_json_schema(),
                },
                "application/x-www-form-urlencoded": {
                    "schema": {
                        "type": "object",
                        "required": ["username", "password"],
                        "properties": {
                            "username": {"type": "string"},
                            "password": {"type": "string", "format": "password"},
                        },
                    },
                },
            },
        },
    },
)
async def login(request: Request, response: Response, session: Session):
    response.headers["Cache-Control"] = "no-store"
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    try:
        if content_type == "application/json":
            payload = Credentials.model_validate(await request.json())
        elif content_type in ("application/x-www-form-urlencoded", "multipart/form-data"):
            form = await request.form()
            payload = Credentials.model_validate({
                "email": form.get("username") or form.get("email"),
                "password": form.get("password"),
            })
        else:
            raise HTTPException(status_code=415, detail="Unsupported content type")
    except (JSONDecodeError, UnicodeDecodeError, ValidationError) as exc:
        raise HTTPException(status_code=422, detail="Invalid request data") from exc
    try:
        user = await verify_credentials(session, payload.email, payload.password)
    except AccountError as exc:
        await session.commit()
        raise HTTPException(status_code=401, detail="Invalid credentials") from exc
    expired = is_password_expired(_account(user), datetime.now(timezone.utc))
    await session.commit()
    if expired:
        return LoginResult(
            password_change_required=True, change_token=create_token(user, "password_change"),
            scope=payload.scope,
        )
    return LoginResult(access_token=create_token(user, "access", payload.scope), scope=payload.scope)


@router.post("/auth/identify")
async def identify(payload: IdentifyInput, request: Request, response: Response, session: Session):
    response.headers["Cache-Control"] = "no-store"
    try:
        next_step = await identity_management(session)[0].identify(
            payload.email, getattr(request.app.state, "allow_initial_administrator", False)
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid user") from exc
    except IdentityError as exc:
        raise _identity_error(exc) from exc
    return {"next": next_step}


async def non_demo_user_exists(session: AsyncSession) -> bool:
    return await identity_management(session)[1].non_demo_user_exists(DEMO_EMAIL)


@router.post("/auth/initial-administrator", status_code=status.HTTP_204_NO_CONTENT)
async def initial_administrator(payload: InitialAdministratorInput, request: Request, session: Session):
    try:
        await identity_management(session)[0].create_initial_administrator(
            payload.email, payload.password, getattr(request.app.state, "allow_initial_administrator", False)
        )
    except IdentityError as exc:
        raise _identity_error(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await session.commit()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.post("/auth/activate", status_code=status.HTTP_204_NO_CONTENT)
async def activate_account(payload: ActivationInput, session: Session):
    try:
        await activate(session, payload.token, payload.password, payload.email)
        await session.commit()
    except AccountError as exc:
        raise HTTPException(status_code=400, detail="Invalid or expired activation") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.post("/auth/password", status_code=status.HTTP_204_NO_CONTENT)
async def update_password(payload: PasswordChange, session: Session, token: Token):
    try:
        user = await token_user(session, token, "access")
    except HTTPException:
        user = await token_user(session, token, "password_change")
    try:
        await change_password(session, user.id, payload.current_password, payload.new_password)
        await session.commit()
    except AccountError as exc:
        await session.commit()
        raise HTTPException(status_code=401, detail="Invalid credentials") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.get("/auth/me", response_model=UserRead)
async def me(user: CurrentUser):
    return user


@router.post("/users", response_model=NewAccount, status_code=status.HTTP_201_CREATED)
async def create_user(payload: UserCreate, response: Response, session: Session, actor: CurrentUser, delivery: Delivery):
    service, repository = invitation_service(session, delivery)
    try:
        account = await service.create(UserRole(actor.role), payload.email, payload.full_name, payload.role)
    except IdentityError as exc:
        raise _identity_error(exc) from exc
    except (InvitationConfigurationError, InvitationUnconfirmedError) as exc:
        raise _invitation_error(exc) from exc
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="User already exists") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    response.headers["Cache-Control"] = "no-store"
    user = repository.loaded_user(account.id)
    return NewAccount(user=UserRead.model_validate(user))


@router.get("/users", response_model=list[UserListItem])
async def list_users(session: Session, actor: CurrentUser):
    try:
        users = await identity_management(session)[0].list_users(_account(actor))
    except IdentityError as exc:
        raise _identity_error(exc) from exc
    linked = await sso_repository(session).issuers_by_user([user.id for user in users])
    providers = await _configured_sso_providers(session)
    return [UserListItem(
        id=user.id, email=user.email, full_name=user.full_name, role=user.role, is_active=user.is_active,
        session_minutes=user.session_minutes,
        external_providers=[ExternalProviderRead(id=p.id, name=p.name) for p in providers
                            if p.issuer in linked.get(user.id, set())],
    ) for user in users]


@router.patch("/users/{user_id}", response_model=UserRead)
async def update_user(user_id: UUID, payload: UserUpdate, session: Session, actor: CurrentUser):
    require_admin(actor)
    service, repository = identity_management(session)
    try:
        await service.update_user(_account(actor), user_id, payload.model_dump(exclude_unset=True))
    except IdentityError as exc:
        raise _identity_error(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="User already exists") from exc
    return repository.loaded_user(user_id)


@router.post("/users/{user_id}/activation")
async def reissue_activation(user_id: UUID, response: Response, session: Session, actor: CurrentUser, delivery: Delivery):
    service, _ = invitation_service(session, delivery)
    try:
        await service.reissue(UserRole(actor.role), user_id)
    except IdentityError as exc:
        raise _identity_error(exc) from exc
    except (InvitationConfigurationError, InvitationUnconfirmedError) as exc:
        raise _invitation_error(exc) from exc
    except AccountError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    response.headers["Cache-Control"] = "no-store"
    return {"sent": True}


@router.delete("/users/{user_id}/activation", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_activation(user_id: UUID, session: Session, actor: CurrentUser):
    require_admin(actor)
    try:
        await identity_management(session)[0].revoke_activation(_account(actor), user_id)
    except IdentityError as exc:
        raise _identity_error(exc) from exc
    await session.commit()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(user_id: UUID, session: Session, actor: CurrentUser):
    require_admin(actor)
    try:
        await identity_management(session)[0].delete_user(_account(actor), user_id)
    except IdentityError as exc:
        raise _identity_error(exc) from exc
    await session.commit()
    return Response(status_code=204)


@router.get("/groups", response_model=list[GroupRead])
async def list_groups(session: Session, actor: CurrentUser):
    return await identity_management(session)[0].list_groups(_account(actor))


@router.post("/groups", response_model=GroupRead, status_code=status.HTTP_201_CREATED)
async def create_group(payload: GroupCreate, session: Session, actor: CurrentUser):
    require_admin(actor)
    service, repository = identity_management(session)
    group_id = await service.create_group(_account(actor), payload.name, payload.description)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Group already exists") from exc
    group = repository.loaded_group(group_id)
    return GroupRead(id=group.id, name=group.name, description=group.description, can_manage=True)


@router.patch("/groups/{group_id}", response_model=GroupRead)
async def update_group(group_id: UUID, payload: GroupUpdate, session: Session, actor: CurrentUser):
    require_admin(actor)
    service, repository = identity_management(session)
    try:
        await service.update_group(_account(actor), group_id, payload.model_dump(exclude_unset=True))
    except IdentityError as exc:
        raise _identity_error(exc) from exc
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Group already exists") from exc
    group = repository.loaded_group(group_id)
    return GroupRead(id=group.id, name=group.name, description=group.description, can_manage=True)


@router.delete("/groups/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_group(group_id: UUID, session: Session, actor: CurrentUser):
    require_admin(actor)
    try:
        await identity_management(session)[0].delete_group(_account(actor), group_id)
    except IdentityError as exc:
        raise _identity_error(exc) from exc
    await session.commit()
    return Response(status_code=204)


@router.put("/groups/{group_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def assign_member(
    group_id: UUID, user_id: UUID, payload: MembershipInput, session: Session, actor: CurrentUser
):
    try:
        await identity_management(session)[0].assign_member(_account(actor), group_id, user_id, payload.is_manager)
    except IdentityError as exc:
        raise _identity_error(exc) from exc
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Membership changed concurrently") from exc
    return Response(status_code=204)


@router.get("/groups/{group_id}/members", response_model=list[GroupMemberRead])
async def list_members(group_id: UUID, session: Session, actor: CurrentUser):
    try:
        members = await identity_management(session)[0].list_members(_account(actor), group_id)
    except IdentityError as exc:
        raise _identity_error(exc) from exc
    return [
        GroupMemberRead(**UserRead.model_validate(member.user).model_dump(), is_manager=member.is_manager)
        for member in members
    ]


@router.delete("/groups/{group_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(group_id: UUID, user_id: UUID, session: Session, actor: CurrentUser):
    try:
        await identity_management(session)[0].remove_member(_account(actor), group_id, user_id)
    except IdentityError as exc:
        raise _identity_error(exc) from exc
    await session.commit()
    return Response(status_code=204)


@router.get("/groups/{group_id}/resources", response_model=list[GrantRead])
async def list_resources(group_id: UUID, session: Session, actor: CurrentUser):
    try:
        return await identity_management(session)[0].list_resources(_account(actor), group_id)
    except IdentityError as exc:
        raise _identity_error(exc) from exc


@router.put(
    "/groups/{group_id}/resources/{resource_type}/{resource_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def assign_resource(
    group_id: UUID, resource_type: ResourceType, resource_id: UUID,
    request: Request, session: Session, actor: CurrentUser,
):
    try:
        await grant_resource(
            session, actor, group_id, resource_type, resource_id, request.app.state.resource_exists
        )
        await session.commit()
    except ResourceAccessError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Resource assignment changed concurrently") from exc
    return Response(status_code=204)


@router.delete(
    "/groups/{group_id}/resources/{resource_type}/{resource_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def remove_resource(
    group_id: UUID, resource_type: ResourceType, resource_id: UUID,
    session: Session, actor: CurrentUser,
):
    try:
        await identity_management(session)[0].remove_resource(_account(actor), group_id, resource_type, resource_id)
    except IdentityError as exc:
        raise _identity_error(exc) from exc
    await session.commit()
    return Response(status_code=204)


@router.get("/resources/{resource_type}/{resource_id}/assignments", response_model=ResourceAssignmentsRead)
async def get_resource_assignments(
    resource_type: ResourceType, resource_id: UUID, session: Session, actor: CurrentUser,
):
    try:
        groups, users = await resource_assignments(session, actor, resource_type, resource_id)
    except ResourceAccessError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return ResourceAssignmentsRead(group_ids=sorted(groups), user_ids=sorted(users))


@router.get("/users/{user_id}/resources/{resource_type}", response_model=list[UUID])
async def list_user_resources(user_id: UUID, resource_type: ResourceType, session: Session, actor: CurrentUser):
    try:
        return await user_resource_ids(session, actor, user_id, resource_type)
    except ResourceAccessError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.put(
    "/users/{user_id}/resources/{resource_type}/{resource_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def assign_user_resource(
    user_id: UUID, resource_type: ResourceType, resource_id: UUID,
    request: Request, session: Session, actor: CurrentUser,
):
    try:
        await grant_user_resource(
            session, actor, user_id, resource_type, resource_id, request.app.state.resource_exists
        )
        await session.commit()
    except ResourceAccessError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Resource assignment changed concurrently") from exc
    return Response(status_code=204)


@router.delete(
    "/users/{user_id}/resources/{resource_type}/{resource_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def revoke_user_resource_route(
    user_id: UUID, resource_type: ResourceType, resource_id: UUID,
    session: Session, actor: CurrentUser,
):
    try:
        await revoke_user_resource(session, actor, user_id, resource_type, resource_id)
        await session.commit()
    except ResourceAccessError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return Response(status_code=204)
