import asyncio
from datetime import datetime, timezone
from collections.abc import Awaitable, Callable
from json import JSONDecodeError
from typing import Annotated, Literal
from uuid import UUID

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.authorization import UserRole
from app.domain.password_policy import password_expired, validate_password
from app.core.security import get_password_hash
from app.db.seed import DEMO_EMAIL
from app.identity.accounts import (
    PASSWORD_MAX_AGE_DAYS, AccountError, activate, change_password, create_account,
    issue_activation, normalize_email, verify_credentials,
)
from app.identity.grants import ResourceAccessError, ResourceType, grant_resource
from app.identity.models import Activation, GroupMembership, IdentityGroup, IdentityUser, ResourceGrant
from app.identity.tokens import create_token, decode_token, execution_allowed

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

        return safe_handler


router = APIRouter(route_class=IdentityRoute)
oauth2 = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")
IDENTITY_AUTH_LOCK = 7821301006


async def identity_session(request: Request):
    async with request.app.state.identity_sessions() as session:
        yield session


Session = Annotated[AsyncSession, Depends(identity_session)]
Token = Annotated[str, Depends(oauth2)]


async def token_user(session: AsyncSession, token: str, purpose: str) -> IdentityUser:
    unauthorized = HTTPException(status_code=401, detail="Invalid or expired credentials")
    try:
        user_id, version = decode_token(token, purpose)
    except jwt.InvalidTokenError as exc:
        raise unauthorized from exc
    # Take the common lock before user rows to avoid cross-administrator deadlocks.
    await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": IDENTITY_AUTH_LOCK})
    user = await session.scalar(
        select(IdentityUser).where(IdentityUser.id == user_id).with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    if user is None or not user.is_active or user.token_version != version or user.password_hash is None:
        raise unauthorized
    return user


async def current_user(session: Session, token: Token) -> IdentityUser:
    user = await token_user(session, token, "access")
    if user.password_changed_at is None or password_expired(
        user.password_changed_at, datetime.now(timezone.utc), PASSWORD_MAX_AGE_DAYS
    ):
        raise HTTPException(status_code=403, detail="Password change required")
    return user


CurrentUser = Annotated[IdentityUser, Depends(current_user)]


async def require_execution_access(token: Token, actor: CurrentUser) -> IdentityUser:
    try:
        allowed = execution_allowed(token)
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired credentials") from exc
    if not allowed:
        raise HTTPException(status_code=403, detail="Execution is not allowed")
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
    email: str | None = Field(default=None, min_length=1, max_length=255)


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


class NewAccount(BaseModel):
    user: UserRead
    activation_token: str


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str | None = Field(default=None, min_length=1, max_length=255)
    full_name: str | None = Field(default=None, max_length=255)
    role: UserRole | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def reject_nulls(self):
        for field in self.model_fields_set - {"full_name"}:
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


def require_admin(actor: IdentityUser) -> None:
    if actor.role != UserRole.ADMINISTRATOR:
        raise HTTPException(status_code=403, detail="Administrator required")


async def require_group_manager(session: AsyncSession, actor: IdentityUser, group_id: UUID) -> None:
    if actor.role == UserRole.ADMINISTRATOR:
        return
    membership = await session.scalar(select(GroupMembership).where(
        GroupMembership.user_id == actor.id, GroupMembership.group_id == group_id,
        GroupMembership.is_manager.is_(True),
    ))
    if actor.role != UserRole.MANAGER or membership is None:
        raise HTTPException(status_code=403, detail="Group manager required")


async def require_user(session: AsyncSession, user_id: UUID) -> IdentityUser:
    user = await session.get(IdentityUser, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


async def require_group(session: AsyncSession, group_id: UUID) -> IdentityGroup:
    group = await session.get(IdentityGroup, group_id)
    if group is None:
        raise HTTPException(status_code=404, detail="Group not found")
    return group


async def protect_last_administrator(
    session: AsyncSession, user: IdentityUser, next_role: str, next_active: bool
) -> None:
    await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": IDENTITY_AUTH_LOCK})
    await session.refresh(user)
    if user.role == UserRole.ADMINISTRATOR and user.is_active and (
        next_role != UserRole.ADMINISTRATOR or not next_active
    ):
        active = await session.scalar(select(func.count()).select_from(IdentityUser).where(
            IdentityUser.role == UserRole.ADMINISTRATOR.value, IdentityUser.is_active.is_(True),
            IdentityUser.password_hash.is_not(None),
        ))
        total = await session.scalar(select(func.count()).select_from(IdentityUser).where(
            IdentityUser.role == UserRole.ADMINISTRATOR.value, IdentityUser.is_active.is_(True),
        ))
        if (user.password_hash is not None and active == 1) or (active == 0 and total == 1):
            raise HTTPException(status_code=409, detail="Cannot remove the last administrator")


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
    expired = user.password_changed_at is None or password_expired(
        user.password_changed_at, datetime.now(timezone.utc), PASSWORD_MAX_AGE_DAYS
    )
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
        email = normalize_email(payload.email)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid user") from exc
    if email == DEMO_EMAIL:
        return {"next": "password"}
    user = await session.scalar(select(IdentityUser).where(IdentityUser.email == email))
    if user is not None and user.is_active and user.password_hash is None:
        return {"next": "activation"}
    if user is None and not await non_demo_user_exists(session):
        if not getattr(request.app.state, "allow_initial_administrator", False):
            raise HTTPException(status_code=503, detail="Initial administrator setup is disabled")
        return {"next": "initial_administrator"}
    return {"next": "password"}


async def non_demo_user_exists(session: AsyncSession) -> bool:
    return await session.scalar(
        select(IdentityUser.id).where(func.lower(IdentityUser.email) != DEMO_EMAIL).limit(1)
    ) is not None


@router.post("/auth/initial-administrator", status_code=status.HTTP_204_NO_CONTENT)
async def initial_administrator(payload: InitialAdministratorInput, request: Request, session: Session):
    if not getattr(request.app.state, "allow_initial_administrator", False):
        raise HTTPException(status_code=403, detail="Initial administrator setup is disabled")
    try:
        email = normalize_email(payload.email)
        if email == DEMO_EMAIL:
            raise ValueError("The demo account cannot be the initial administrator")
        validate_password(payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": IDENTITY_AUTH_LOCK})
    if await non_demo_user_exists(session):
        raise HTTPException(status_code=409, detail="An account already exists")
    hashed_password = await asyncio.to_thread(get_password_hash, payload.password)
    session.add(IdentityUser(
        email=email, role=UserRole.ADMINISTRATOR.value, password_hash=hashed_password,
        password_changed_at=datetime.now(timezone.utc),
    ))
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
async def create_user(payload: UserCreate, response: Response, session: Session, actor: CurrentUser):
    require_admin(actor)
    try:
        user, token = await create_account(session, payload.email, payload.full_name, payload.role)
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="User already exists") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    response.headers["Cache-Control"] = "no-store"
    return NewAccount(user=UserRead.model_validate(user), activation_token=token)


@router.get("/users", response_model=list[UserRead])
async def list_users(session: Session, actor: CurrentUser):
    query = select(IdentityUser)
    if actor.role == UserRole.MANAGER:
        managed = await session.scalar(select(GroupMembership.id).where(
            GroupMembership.user_id == actor.id, GroupMembership.is_manager.is_(True)
        ).limit(1))
        if managed is None:
            raise HTTPException(status_code=403, detail="Group manager required")
        query = query.where(IdentityUser.role == UserRole.DEVELOPER.value, IdentityUser.is_active.is_(True))
    else:
        require_admin(actor)
    return (await session.scalars(query.order_by(IdentityUser.email))).all()


@router.patch("/users/{user_id}", response_model=UserRead)
async def update_user(user_id: UUID, payload: UserUpdate, session: Session, actor: CurrentUser):
    require_admin(actor)
    user = await require_user(session, user_id)
    changes = payload.model_dump(exclude_unset=True)
    if "email" in changes:
        try:
            changes["email"] = normalize_email(changes["email"])
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    await protect_last_administrator(
        session, user, changes.get("role", user.role), changes.get("is_active", user.is_active)
    )
    email_changed = "email" in changes and changes["email"] != user.email
    if email_changed and user.password_hash is None:
        await session.execute(delete(Activation).where(Activation.user_id == user.id))
    for key, value in changes.items():
        setattr(user, key, value)
    if email_changed or "role" in changes or "is_active" in changes:
        user.token_version += 1
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="User already exists") from exc
    return user


@router.post("/users/{user_id}/activation")
async def reissue_activation(user_id: UUID, response: Response, session: Session, actor: CurrentUser):
    require_admin(actor)
    user = await require_user(session, user_id)
    try:
        token = await issue_activation(session, user)
        await session.commit()
    except AccountError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    response.headers["Cache-Control"] = "no-store"
    return {"activation_token": token}


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(user_id: UUID, session: Session, actor: CurrentUser):
    require_admin(actor)
    user = await require_user(session, user_id)
    await protect_last_administrator(session, user, user.role, False)
    await session.delete(user)
    await session.commit()
    return Response(status_code=204)


@router.get("/groups", response_model=list[GroupRead])
async def list_groups(session: Session, actor: CurrentUser):
    if actor.role == UserRole.ADMINISTRATOR:
        groups = (await session.scalars(select(IdentityGroup).order_by(IdentityGroup.name))).all()
        return [GroupRead(id=group.id, name=group.name, description=group.description, can_manage=True)
                for group in groups]
    groups = (await session.execute(
        select(IdentityGroup, GroupMembership.is_manager)
        .join(GroupMembership, GroupMembership.group_id == IdentityGroup.id)
        .where(GroupMembership.user_id == actor.id).order_by(IdentityGroup.name)
    )).all()
    return [
        GroupRead(id=group.id, name=group.name, description=group.description,
                  can_manage=actor.role == UserRole.MANAGER and is_manager)
        for group, is_manager in groups
    ]


@router.post("/groups", response_model=GroupRead, status_code=status.HTTP_201_CREATED)
async def create_group(payload: GroupCreate, session: Session, actor: CurrentUser):
    require_admin(actor)
    group = IdentityGroup(**payload.model_dump())
    session.add(group)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Group already exists") from exc
    return GroupRead(id=group.id, name=group.name, description=group.description, can_manage=True)


@router.patch("/groups/{group_id}", response_model=GroupRead)
async def update_group(group_id: UUID, payload: GroupUpdate, session: Session, actor: CurrentUser):
    require_admin(actor)
    group = await require_group(session, group_id)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(group, key, value)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Group already exists") from exc
    return GroupRead(id=group.id, name=group.name, description=group.description, can_manage=True)


@router.delete("/groups/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_group(group_id: UUID, session: Session, actor: CurrentUser):
    require_admin(actor)
    group = await require_group(session, group_id)
    await session.delete(group)
    await session.commit()
    return Response(status_code=204)


@router.put("/groups/{group_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def assign_member(
    group_id: UUID, user_id: UUID, payload: MembershipInput, session: Session, actor: CurrentUser
):
    await require_group(session, group_id)
    await require_group_manager(session, actor, group_id)
    user = await require_user(session, user_id)
    if actor.role != UserRole.ADMINISTRATOR and (user.role != UserRole.DEVELOPER or payload.is_manager):
        raise HTTPException(status_code=403, detail="Managers can only assign developers")
    if payload.is_manager and user.role != UserRole.MANAGER:
        raise HTTPException(status_code=422, detail="Only managers can manage groups")
    membership = await session.scalar(select(GroupMembership).where(
        GroupMembership.user_id == user_id, GroupMembership.group_id == group_id
    ))
    if membership is None:
        session.add(GroupMembership(user_id=user_id, group_id=group_id, is_manager=payload.is_manager))
    else:
        membership.is_manager = payload.is_manager
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Membership changed concurrently") from exc
    return Response(status_code=204)


@router.get("/groups/{group_id}/members", response_model=list[GroupMemberRead])
async def list_members(group_id: UUID, session: Session, actor: CurrentUser):
    await require_group(session, group_id)
    await require_group_manager(session, actor, group_id)
    members = (await session.execute(
        select(IdentityUser, GroupMembership.is_manager)
        .join(GroupMembership, GroupMembership.user_id == IdentityUser.id)
        .where(GroupMembership.group_id == group_id).order_by(IdentityUser.email)
    )).all()
    return [
        GroupMemberRead(**UserRead.model_validate(user).model_dump(), is_manager=is_manager)
        for user, is_manager in members
    ]


@router.delete("/groups/{group_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(group_id: UUID, user_id: UUID, session: Session, actor: CurrentUser):
    await require_group(session, group_id)
    await require_group_manager(session, actor, group_id)
    user = await require_user(session, user_id)
    if actor.role != UserRole.ADMINISTRATOR and user.role != UserRole.DEVELOPER:
        raise HTTPException(status_code=403, detail="Managers can only remove developers")
    membership = await session.scalar(select(GroupMembership).where(
        GroupMembership.user_id == user_id, GroupMembership.group_id == group_id
    ))
    if membership is None:
        raise HTTPException(status_code=404, detail="Membership not found")
    await session.delete(membership)
    await session.commit()
    return Response(status_code=204)


@router.get("/groups/{group_id}/resources", response_model=list[GrantRead])
async def list_resources(group_id: UUID, session: Session, actor: CurrentUser):
    await require_group(session, group_id)
    if actor.role != UserRole.ADMINISTRATOR:
        membership = await session.scalar(select(GroupMembership.id).where(
            GroupMembership.user_id == actor.id, GroupMembership.group_id == group_id
        ))
        if membership is None:
            raise HTTPException(status_code=403, detail="Group membership required")
    return (await session.scalars(select(ResourceGrant).where(
        ResourceGrant.group_id == group_id
    ).order_by(ResourceGrant.resource_type, ResourceGrant.resource_id))).all()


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
    await require_group(session, group_id)
    await require_group_manager(session, actor, group_id)
    grant = await session.scalar(select(ResourceGrant).where(
        ResourceGrant.group_id == group_id, ResourceGrant.resource_type == resource_type.value,
        ResourceGrant.resource_id == resource_id,
    ))
    if grant is None:
        raise HTTPException(status_code=404, detail="Resource assignment not found")
    await session.delete(grant)
    await session.commit()
    return Response(status_code=204)
