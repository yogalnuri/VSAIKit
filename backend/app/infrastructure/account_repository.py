"""Identity-database account repository and password hashing adapter."""

import asyncio
from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.accounts import Account, Activation
from app.core.security import get_password_hash, verify_password
from app.domain.authorization import UserRole
from app.identity.models import Activation as ActivationRow
from app.identity.models import IdentityUser


class SqlAlchemyAccountRepository:
    def __init__(self, session: AsyncSession):
        self._session = session
        self._users: dict[UUID, IdentityUser] = {}
        self._activations: dict[str, ActivationRow] = {}

    def _account(self, user: IdentityUser) -> Account:
        self._users[user.id] = user
        return Account(
            user.id, user.email, user.is_active, user.password_hash, user.password_changed_at,
            user.token_version, user.failed_attempts, user.locked_until,
        )

    async def create(self, email: str, full_name: str | None, role: UserRole) -> Account:
        user = IdentityUser(email=email, full_name=full_name, role=role.value)
        self._session.add(user)
        await self._session.flush()
        return self._account(user)

    async def user_by_id(self, user_id: UUID) -> Account | None:
        user = await self._session.scalar(
            select(IdentityUser).where(IdentityUser.id == user_id).with_for_update()
            .execution_options(populate_existing=True)
        )
        return None if user is None else self._account(user)

    async def user_by_email(self, email: str) -> Account | None:
        user = await self._session.scalar(select(IdentityUser).where(IdentityUser.email == email).with_for_update())
        return None if user is None else self._account(user)

    async def activation_user_id(self, digest: str) -> UUID | None:
        return await self._session.scalar(select(ActivationRow.user_id).where(ActivationRow.token_hash == digest))

    async def activation(self, digest: str) -> Activation | None:
        row = await self._session.scalar(select(ActivationRow).where(ActivationRow.token_hash == digest).with_for_update())
        if row is None:
            return None
        self._activations[digest] = row
        return Activation(row.user_id, row.expires_at, row.used_at)

    async def replace_activation(self, user_id: UUID, digest: str, expires_at: datetime) -> None:
        await self._session.execute(delete(ActivationRow).where(ActivationRow.user_id == user_id))
        self._session.add(ActivationRow(token_hash=digest, user_id=user_id, expires_at=expires_at))

    async def use_activation(self, digest: str, used_at: datetime) -> None:
        self._activations[digest].used_at = used_at

    def save_user(self, user: Account) -> None:
        row = self._users[user.id]
        row.password_hash = user.password_hash
        row.password_changed_at = user.password_changed_at
        row.token_version = user.token_version
        row.failed_attempts = user.failed_attempts
        row.locked_until = user.locked_until

    async def flush(self) -> None:
        await self._session.flush()

    def loaded_user(self, user_id: UUID) -> IdentityUser:
        return self._users[user_id]


class PasswordHashAdapter:
    async def hash(self, password: str) -> str:
        return await asyncio.to_thread(get_password_hash, password)

    async def verify(self, password: str, hashed: str) -> bool:
        return await asyncio.to_thread(verify_password, password, hashed)
