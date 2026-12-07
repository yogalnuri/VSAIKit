"""Persistence of stable OIDC issuer/subject bindings."""

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.sso import ExternalIdentity
from app.identity.models import ExternalIdentityBinding, IdentityUser


class SqlSsoRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def owner(self, identity: ExternalIdentity) -> UUID | None:
        return await self._session.scalar(
            select(ExternalIdentityBinding.user_id).where(
                ExternalIdentityBinding.issuer == identity.issuer,
                ExternalIdentityBinding.subject == identity.subject,
            )
        )

    async def link(self, user_id: UUID, identity: ExternalIdentity) -> None:
        self._session.add(ExternalIdentityBinding(
            user_id=user_id, issuer=identity.issuer, subject=identity.subject,
        ))

    async def issuers(self, user_id: UUID) -> set[str]:
        return set((await self._session.scalars(select(ExternalIdentityBinding.issuer).where(
            ExternalIdentityBinding.user_id == user_id,
        ))).all())

    async def issuers_by_user(self, user_ids: list[UUID]) -> dict[UUID, set[str]]:
        result: dict[UUID, set[str]] = {user_id: set() for user_id in user_ids}
        rows = await self._session.execute(select(
            ExternalIdentityBinding.user_id, ExternalIdentityBinding.issuer,
        ).where(ExternalIdentityBinding.user_id.in_(user_ids)))
        for user_id, issuer in rows:
            result[user_id].add(issuer)
        return result

    async def unlink(self, user_id: UUID, issuer: str) -> bool:
        result = await self._session.execute(delete(ExternalIdentityBinding).where(
            ExternalIdentityBinding.user_id == user_id, ExternalIdentityBinding.issuer == issuer,
        ))
        if result.rowcount:
            user = await self._session.get(IdentityUser, user_id)
            if user is None:
                raise RuntimeError("Identity user disappeared")
            user.token_version += 1
            return True
        return False

