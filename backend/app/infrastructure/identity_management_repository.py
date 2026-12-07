"""Identity database persistence for account and group use cases."""

from typing import Any
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.bootstrap import IDENTITY_AUTH_LOCK
from app.application.identity_management import GroupMember, IdentityAccount, IdentityGroup, ResourceAssignment
from app.domain.authorization import ResourceType, UserRole
from app.identity.models import Activation, GroupMembership, IdentityGroup as GroupRow, IdentityUser, ResourceGrant


class SqlAlchemyIdentityManagementRepository:
    def __init__(self, session: AsyncSession):
        self._session = session
        self._users: dict[UUID, IdentityUser] = {}
        self._groups: dict[UUID, GroupRow] = {}

    def _account(self, user: IdentityUser) -> IdentityAccount:
        self._users[user.id] = user
        return IdentityAccount(user.id, user.email, user.full_name, UserRole(user.role), user.is_active,
                               user.password_hash, user.password_changed_at, user.token_version,
                               user.session_minutes)

    def _group(self, group: GroupRow) -> IdentityGroup:
        self._groups[group.id] = group
        return IdentityGroup(group.id, group.name, group.description)

    def loaded_user(self, item_id: UUID) -> IdentityUser:
        return self._users[item_id]

    def loaded_group(self, item_id: UUID) -> GroupRow:
        return self._groups[item_id]

    async def lock_auth(self) -> None:
        await self._session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": IDENTITY_AUTH_LOCK})

    async def token_user(self, user_id: UUID) -> IdentityAccount | None:
        await self.lock_auth()
        user = await self._session.scalar(select(IdentityUser).where(IdentityUser.id == user_id)
            .with_for_update(read=True).execution_options(populate_existing=True))
        return None if user is None else self._account(user)

    async def user(self, user_id: UUID) -> IdentityAccount | None:
        user = await self._session.get(IdentityUser, user_id)
        return None if user is None else self._account(user)

    async def user_by_email(self, email: str) -> IdentityAccount | None:
        user = await self._session.scalar(select(IdentityUser).where(IdentityUser.email == email))
        return None if user is None else self._account(user)

    async def non_demo_user_exists(self, demo_email: str) -> bool:
        return await self._session.scalar(select(IdentityUser.id).where(
            func.lower(IdentityUser.email) != demo_email).limit(1)) is not None

    async def refresh_user(self, user_id: UUID) -> IdentityAccount:
        user = self._users[user_id]
        await self._session.refresh(user)
        return self._account(user)

    async def administrator_counts(self) -> tuple[int, int]:
        active = await self._session.scalar(select(func.count()).select_from(IdentityUser).where(
            IdentityUser.role == UserRole.ADMINISTRATOR.value, IdentityUser.is_active.is_(True),
            IdentityUser.password_hash.is_not(None)))
        total = await self._session.scalar(select(func.count()).select_from(IdentityUser).where(
            IdentityUser.role == UserRole.ADMINISTRATOR.value, IdentityUser.is_active.is_(True)))
        return int(active or 0), int(total or 0)

    async def create_administrator(self, email: str, password_hash: str, changed_at: datetime) -> None:
        self._session.add(IdentityUser(email=email, role=UserRole.ADMINISTRATOR.value,
                                       password_hash=password_hash, password_changed_at=changed_at))

    async def users(self, developers_only: bool) -> list[IdentityAccount]:
        query = select(IdentityUser)
        if developers_only:
            query = query.where(IdentityUser.role == UserRole.DEVELOPER.value, IdentityUser.is_active.is_(True))
        rows = (await self._session.scalars(query.order_by(IdentityUser.email))).all()
        return [self._account(row) for row in rows]

    def update_user(self, user_id: UUID, changes: dict[str, Any], invalidate_token: bool) -> None:
        user = self._users[user_id]
        for key, value in changes.items():
            setattr(user, key, value)
        if invalidate_token:
            user.token_version += 1

    async def delete_activations(self, user_id: UUID, *, lock: bool = False) -> None:
        if lock:
            await self._session.execute(select(IdentityUser.id).where(IdentityUser.id == user_id).with_for_update())
        await self._session.execute(delete(Activation).where(Activation.user_id == user_id))

    async def delete_user(self, user_id: UUID) -> None:
        await self._session.delete(self._users[user_id])

    async def group(self, group_id: UUID) -> IdentityGroup | None:
        group = await self._session.get(GroupRow, group_id)
        return None if group is None else self._group(group)

    async def groups(self, user_id: UUID | None) -> list[tuple[IdentityGroup, bool]]:
        if user_id is None:
            groups = (await self._session.scalars(select(GroupRow).order_by(GroupRow.name))).all()
            return [(self._group(group), True) for group in groups]
        rows = (await self._session.execute(select(GroupRow, GroupMembership.is_manager)
            .join(GroupMembership, GroupMembership.group_id == GroupRow.id)
            .where(GroupMembership.user_id == user_id).order_by(GroupRow.name))).all()
        return [(self._group(group), manager) for group, manager in rows]

    async def create_group(self, name: str, description: str | None) -> UUID:
        group = GroupRow(id=uuid4(), name=name, description=description)
        self._session.add(group)
        self._groups[group.id] = group
        return group.id

    def update_group(self, group_id: UUID, changes: dict[str, Any]) -> None:
        for key, value in changes.items():
            setattr(self._groups[group_id], key, value)

    async def delete_group(self, group_id: UUID) -> None:
        await self._session.delete(self._groups[group_id])

    async def membership(self, user_id: UUID, group_id: UUID) -> bool | None:
        row = await self._session.scalar(select(GroupMembership).where(
            GroupMembership.user_id == user_id, GroupMembership.group_id == group_id))
        return None if row is None else row.is_manager

    async def has_managed_group(self, user_id: UUID) -> bool:
        return await self._session.scalar(select(GroupMembership.id).where(
            GroupMembership.user_id == user_id, GroupMembership.is_manager.is_(True)).limit(1)) is not None

    async def set_membership(self, user_id: UUID, group_id: UUID, is_manager: bool) -> None:
        row = await self._session.scalar(select(GroupMembership).where(
            GroupMembership.user_id == user_id, GroupMembership.group_id == group_id))
        if row is None:
            self._session.add(GroupMembership(user_id=user_id, group_id=group_id, is_manager=is_manager))
        else:
            row.is_manager = is_manager

    async def members(self, group_id: UUID) -> list[GroupMember]:
        rows = (await self._session.execute(select(IdentityUser, GroupMembership.is_manager)
            .join(GroupMembership, GroupMembership.user_id == IdentityUser.id)
            .where(GroupMembership.group_id == group_id).order_by(IdentityUser.email))).all()
        return [GroupMember(self._account(user), manager) for user, manager in rows]

    async def delete_membership(self, user_id: UUID, group_id: UUID) -> bool:
        row = await self._session.scalar(select(GroupMembership).where(
            GroupMembership.user_id == user_id, GroupMembership.group_id == group_id))
        if row is None:
            return False
        await self._session.delete(row)
        return True

    async def resources(self, group_id: UUID) -> list[ResourceAssignment]:
        rows = (await self._session.scalars(select(ResourceGrant).where(
            ResourceGrant.group_id == group_id).order_by(ResourceGrant.resource_type, ResourceGrant.resource_id))).all()
        return [ResourceAssignment(ResourceType(row.resource_type), row.resource_id) for row in rows]

    async def delete_resource(self, group_id: UUID, kind: ResourceType, item_id: UUID) -> bool:
        row = await self._session.scalar(select(ResourceGrant).where(
            ResourceGrant.group_id == group_id, ResourceGrant.resource_type == kind.value,
            ResourceGrant.resource_id == item_id))
        if row is None:
            return False
        await self._session.delete(row)
        return True
