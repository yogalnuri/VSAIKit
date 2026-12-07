"""Identity authentication, account administration and group membership policies."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from app.application.accounts import PASSWORD_MAX_AGE_DAYS, PasswordHasher, normalize_email
from app.domain.authorization import ResourceType, UserRole
from app.domain.password_policy import password_expired, validate_password


class IdentityError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class IdentityAccount:
    id: UUID
    email: str
    full_name: str | None
    role: UserRole
    is_active: bool
    password_hash: str | None = field(repr=False)
    password_changed_at: datetime | None
    token_version: int
    session_minutes: int | None = None


@dataclass(frozen=True)
class IdentityGroup:
    id: UUID
    name: str
    description: str | None
    can_manage: bool = False


@dataclass(frozen=True)
class GroupMember:
    user: IdentityAccount
    is_manager: bool


@dataclass(frozen=True)
class ResourceAssignment:
    resource_type: ResourceType
    resource_id: UUID


class IdentityRepository(Protocol):
    async def token_user(self, user_id: UUID) -> IdentityAccount | None: ...
    async def user(self, user_id: UUID) -> IdentityAccount | None: ...
    async def user_by_email(self, email: str) -> IdentityAccount | None: ...
    async def non_demo_user_exists(self, demo_email: str) -> bool: ...
    async def lock_auth(self) -> None: ...
    async def refresh_user(self, user_id: UUID) -> IdentityAccount: ...
    async def administrator_counts(self) -> tuple[int, int]: ...
    async def create_administrator(self, email: str, password_hash: str, changed_at: datetime) -> None: ...
    async def users(self, developers_only: bool) -> list[IdentityAccount]: ...
    def update_user(self, user_id: UUID, changes: dict[str, Any], invalidate_token: bool) -> None: ...
    async def delete_activations(self, user_id: UUID, *, lock: bool = False) -> None: ...
    async def delete_user(self, user_id: UUID) -> None: ...
    async def group(self, group_id: UUID) -> IdentityGroup | None: ...
    async def groups(self, user_id: UUID | None) -> list[tuple[IdentityGroup, bool]]: ...
    async def create_group(self, name: str, description: str | None) -> UUID: ...
    def update_group(self, group_id: UUID, changes: dict[str, Any]) -> None: ...
    async def delete_group(self, group_id: UUID) -> None: ...
    async def membership(self, user_id: UUID, group_id: UUID) -> bool | None: ...
    async def has_managed_group(self, user_id: UUID) -> bool: ...
    async def set_membership(self, user_id: UUID, group_id: UUID, is_manager: bool) -> None: ...
    async def members(self, group_id: UUID) -> list[GroupMember]: ...
    async def delete_membership(self, user_id: UUID, group_id: UUID) -> bool: ...
    async def resources(self, group_id: UUID) -> list[ResourceAssignment]: ...
    async def delete_resource(self, group_id: UUID, kind: ResourceType, item_id: UUID) -> bool: ...


def require_admin(role: UserRole) -> None:
    if role != UserRole.ADMINISTRATOR:
        raise IdentityError("forbidden", "Administrator required")


def is_password_expired(user: IdentityAccount, now: datetime) -> bool:
    return user.password_changed_at is None or password_expired(
        user.password_changed_at, now, PASSWORD_MAX_AGE_DAYS
    )


def require_unexpired_password(user: IdentityAccount, now: datetime) -> None:
    if is_password_expired(user, now):
        raise IdentityError("password_expired", "Password change required")


class IdentityManagement:
    def __init__(self, repository: IdentityRepository, hasher: PasswordHasher, now: Callable[[], datetime], demo: str):
        self._repository, self._hasher, self._now, self._demo = repository, hasher, now, demo

    async def token_user(self, user_id: UUID, version: int) -> IdentityAccount:
        user = await self._repository.token_user(user_id)
        if user is None or not user.is_active or user.token_version != version or user.password_hash is None:
            raise IdentityError("unauthorized", "Invalid or expired credentials")
        return user

    async def sso_user(self, user_id: UUID) -> IdentityAccount:
        user = await self._repository.user(user_id)
        if user is None or not user.is_active:
            raise IdentityError("unauthorized", "Invalid or expired credentials")
        return user

    async def require_user(self, user_id: UUID) -> IdentityAccount:
        user = await self._repository.user(user_id)
        if user is None:
            raise IdentityError("not_found", "User not found")
        return user

    async def require_group(self, group_id: UUID) -> IdentityGroup:
        group = await self._repository.group(group_id)
        if group is None:
            raise IdentityError("not_found", "Group not found")
        return group

    async def require_manager(self, actor: IdentityAccount, group_id: UUID) -> None:
        if actor.role == UserRole.ADMINISTRATOR:
            return
        membership = await self._repository.membership(actor.id, group_id)
        if actor.role != UserRole.MANAGER or not membership:
            raise IdentityError("forbidden", "Group manager required")

    async def identify(self, email: str, allow_setup: bool) -> str:
        email = normalize_email(email)
        if email == self._demo:
            return "password"
        user = await self._repository.user_by_email(email)
        if user is not None and user.is_active and user.password_hash is None:
            return "activation"
        if user is None and not await self._repository.non_demo_user_exists(self._demo):
            if not allow_setup:
                raise IdentityError("unavailable", "Initial administrator setup is disabled")
            return "initial_administrator"
        return "password"

    async def create_initial_administrator(self, email: str, password: str, allow_setup: bool) -> None:
        if not allow_setup:
            raise IdentityError("forbidden", "Initial administrator setup is disabled")
        email = normalize_email(email)
        if email == self._demo:
            raise ValueError("The demo account cannot be the initial administrator")
        validate_password(password)
        await self._repository.lock_auth()
        if await self._repository.non_demo_user_exists(self._demo):
            raise IdentityError("conflict", "An account already exists")
        await self._repository.create_administrator(email, await self._hasher.hash(password), self._now())

    async def protect_last_administrator(self, user_id: UUID, next_role: str, next_active: bool) -> IdentityAccount:
        await self._repository.lock_auth()
        user = await self._repository.refresh_user(user_id)
        if user.role == UserRole.ADMINISTRATOR and user.is_active and (
            next_role != UserRole.ADMINISTRATOR or not next_active
        ):
            active, total = await self._repository.administrator_counts()
            if (user.password_hash is not None and active == 1) or (active == 0 and total == 1):
                raise IdentityError("conflict", "Cannot remove the last administrator")
        return user

    async def list_users(self, actor: IdentityAccount) -> list[IdentityAccount]:
        if actor.role == UserRole.MANAGER:
            if not await self._repository.has_managed_group(actor.id):
                raise IdentityError("forbidden", "Group manager required")
            return await self._repository.users(True)
        require_admin(actor.role)
        return await self._repository.users(False)

    async def update_user(self, actor: IdentityAccount, user_id: UUID, changes: dict[str, Any]) -> None:
        require_admin(actor.role)
        user = await self.require_user(user_id)
        changes = dict(changes)
        if "email" in changes:
            changes["email"] = normalize_email(changes["email"])
        user = await self.protect_last_administrator(
            user_id, changes.get("role", user.role), changes.get("is_active", user.is_active)
        )
        email_changed = "email" in changes and changes["email"] != user.email
        if email_changed and user.password_hash is None:
            await self._repository.delete_activations(user_id)
        self._repository.update_user(
            user_id, changes, email_changed or "role" in changes or "is_active" in changes
        )

    async def revoke_activation(self, actor: IdentityAccount, user_id: UUID) -> None:
        require_admin(actor.role)
        await self.require_user(user_id)
        await self._repository.delete_activations(user_id, lock=True)

    async def delete_user(self, actor: IdentityAccount, user_id: UUID) -> None:
        require_admin(actor.role)
        user = await self.require_user(user_id)
        await self.protect_last_administrator(user_id, user.role, False)
        await self._repository.delete_user(user_id)

    async def list_groups(self, actor: IdentityAccount) -> list[IdentityGroup]:
        admin = actor.role == UserRole.ADMINISTRATOR
        return [
            IdentityGroup(group.id, group.name, group.description,
                          admin or (actor.role == UserRole.MANAGER and manager))
            for group, manager in await self._repository.groups(None if admin else actor.id)
        ]

    async def create_group(self, actor: IdentityAccount, name: str, description: str | None) -> UUID:
        require_admin(actor.role)
        return await self._repository.create_group(name, description)

    async def update_group(self, actor: IdentityAccount, group_id: UUID, changes: dict[str, Any]) -> None:
        require_admin(actor.role)
        await self.require_group(group_id)
        self._repository.update_group(group_id, changes)

    async def delete_group(self, actor: IdentityAccount, group_id: UUID) -> None:
        require_admin(actor.role)
        await self.require_group(group_id)
        await self._repository.delete_group(group_id)

    async def assign_member(self, actor: IdentityAccount, group_id: UUID, user_id: UUID, is_manager: bool) -> None:
        await self.require_group(group_id)
        await self.require_manager(actor, group_id)
        user = await self.require_user(user_id)
        if actor.role != UserRole.ADMINISTRATOR and (user.role != UserRole.DEVELOPER or is_manager):
            raise IdentityError("forbidden", "Managers can only assign developers")
        if is_manager and user.role != UserRole.MANAGER:
            raise IdentityError("invalid", "Only managers can manage groups")
        await self._repository.set_membership(user_id, group_id, is_manager)

    async def list_members(self, actor: IdentityAccount, group_id: UUID) -> list[GroupMember]:
        await self.require_group(group_id)
        await self.require_manager(actor, group_id)
        return await self._repository.members(group_id)

    async def remove_member(self, actor: IdentityAccount, group_id: UUID, user_id: UUID) -> None:
        await self.require_group(group_id)
        await self.require_manager(actor, group_id)
        user = await self.require_user(user_id)
        if actor.role != UserRole.ADMINISTRATOR and user.role != UserRole.DEVELOPER:
            raise IdentityError("forbidden", "Managers can only remove developers")
        if not await self._repository.delete_membership(user_id, group_id):
            raise IdentityError("not_found", "Membership not found")

    async def list_resources(self, actor: IdentityAccount, group_id: UUID) -> list[ResourceAssignment]:
        await self.require_group(group_id)
        if actor.role != UserRole.ADMINISTRATOR and await self._repository.membership(actor.id, group_id) is None:
            raise IdentityError("forbidden", "Group membership required")
        return await self._repository.resources(group_id)

    async def remove_resource(self, actor: IdentityAccount, group_id: UUID, kind: ResourceType, item_id: UUID) -> None:
        await self.require_group(group_id)
        await self.require_manager(actor, group_id)
        if not await self._repository.delete_resource(group_id, kind, item_id):
            raise IdentityError("not_found", "Resource assignment not found")
