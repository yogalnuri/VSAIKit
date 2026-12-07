"""Use cases for explicitly linked OpenID Connect identities."""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True)
class ExternalIdentity:
    issuer: str
    subject: str
    verified_email: str | None = None


class SsoRepository(Protocol):
    async def owner(self, identity: ExternalIdentity) -> UUID | None: ...
    async def link(self, user_id: UUID, identity: ExternalIdentity) -> None: ...
    async def issuers(self, user_id: UUID) -> set[str]: ...
    async def unlink(self, user_id: UUID, issuer: str) -> bool: ...


class SsoAccounts(Protocol):
    async def active_user_id_for_email(self, email: str) -> UUID | None: ...


class SsoIdentityConflict(Exception):
    pass


class SsoProviderError(Exception):
    pass


async def link_identity(repository: SsoRepository, user_id: UUID, identity: ExternalIdentity) -> None:
    owner = await repository.owner(identity)
    if owner is not None and owner != user_id:
        raise SsoIdentityConflict
    if owner is None:
        await repository.link(user_id, identity)


async def sso_login_user(repository: SsoRepository, accounts: SsoAccounts, identity: ExternalIdentity) -> UUID | None:
    owner = await repository.owner(identity)
    if owner is not None:
        return owner
    if identity.verified_email is None:
        return None
    user_id = await accounts.active_user_id_for_email(identity.verified_email)
    if user_id is None or identity.issuer in await repository.issuers(user_id):
        return None
    await repository.link(user_id, identity)
    return user_id

