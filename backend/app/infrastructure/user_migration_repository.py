"""Session-backed adapter for offline legacy account migration."""

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.user_migration import LegacyUser, MigratedUser
from app.domain.authorization import UserRole
from app.identity.models import IdentityUser
from app.models.user import User


class SqlAlchemyUserMigrationRepository:
    def __init__(self, source: AsyncSession, identity: AsyncSession):
        self._source = source
        self._identity = identity

    def database_names(self) -> tuple[str | None, str | None]:
        return (
            self._source.get_bind().engine.url.database,
            self._identity.get_bind().engine.url.database,
        )

    async def lock_users(self) -> None:
        await self._source.execute(text("LOCK TABLE users IN SHARE MODE"))
        await self._identity.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))

    async def legacy_users(self) -> list[LegacyUser]:
        users = (await self._source.scalars(select(User))).all()
        return [
            LegacyUser(user.id, user.email, user.full_name, user.is_active, user.hashed_password)
            for user in users
        ]

    async def identity_users(self) -> list[MigratedUser]:
        users = (await self._identity.scalars(select(IdentityUser))).all()
        return [
            MigratedUser(
                user.id, user.email, user.full_name, UserRole(user.role), user.is_active,
                user.password_hash, user.password_changed_at,
            ) for user in users
        ]

    def add_identity(self, user: MigratedUser) -> None:
        self._identity.add(IdentityUser(
            id=user.id, email=user.email, full_name=user.full_name, role=user.role.value,
            is_active=user.is_active, password_hash=user.password_hash,
            password_changed_at=user.password_changed_at,
        ))

    async def flush(self) -> None:
        await self._identity.flush()
