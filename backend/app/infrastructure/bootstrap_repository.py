"""Identity-database adapter for initial administrator coordination."""

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.bootstrap import Administrator, IDENTITY_AUTH_LOCK
from app.domain.authorization import UserRole
from app.identity.models import IdentityUser


class SqlAlchemyBootstrapRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def lock(self) -> None:
        await self._session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": IDENTITY_AUTH_LOCK})

    async def existing_administrator(self, demo_email: str) -> Administrator | None:
        user = await self._session.scalar(
            select(IdentityUser).where(
                IdentityUser.role == UserRole.ADMINISTRATOR.value,
                func.lower(IdentityUser.email) != demo_email,
            )
        )
        return None if user is None else Administrator(user.id, user.email)
