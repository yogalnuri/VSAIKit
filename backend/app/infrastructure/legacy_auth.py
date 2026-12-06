"""Legacy account persistence, password verification and token issuance."""

import asyncio
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.legacy_auth import LegacyUser, Scope
from app.core.security import create_access_token, verify_password
from app.models import User


class SqlAlchemyLegacyAuthRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def identify(self, email: str) -> None:
        await self._session.scalar(select(User.id).where(User.email == email))

    async def find_by_email(self, email: str) -> LegacyUser | None:
        user = await self._session.scalar(select(User).where(User.email == email))
        return None if user is None else LegacyUser(user.id, user.is_active, user.hashed_password)


class LegacySecurityAdapter:
    async def verify(self, password: str, hashed: str) -> bool:
        return await asyncio.to_thread(verify_password, password, hashed)

    def issue(self, user_id: UUID, scope: Scope) -> str:
        return create_access_token(str(user_id), scope)
