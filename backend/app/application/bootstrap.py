"""Initial administrator bootstrap decision, with account operations injected."""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.application.accounts import normalize_email
from app.domain.authorization import UserRole

IDENTITY_AUTH_LOCK = 7821301006


@dataclass(frozen=True)
class Administrator:
    id: UUID
    email: str


class BootstrapRepository(Protocol):
    async def lock(self) -> None: ...
    async def existing_administrator(self, demo_email: str) -> Administrator | None: ...


class BootstrapAccounts(Protocol):
    async def issue_activation(self, user_id: UUID) -> str: ...
    async def create(self, email: str, full_name: str | None, role: UserRole) -> tuple[object, str]: ...


def bootstrap_email(email: str, demo_email: str) -> str:
    email = normalize_email(email)
    if email == demo_email:
        raise ValueError("The demo account cannot be the initial administrator")
    return email


async def bootstrap_administrator(
    repository: BootstrapRepository, accounts: BootstrapAccounts,
    email: str, full_name: str | None, reissue: bool, demo_email: str,
) -> str:
    email = bootstrap_email(email, demo_email)
    await repository.lock()
    administrator = await repository.existing_administrator(demo_email)
    if administrator is not None:
        if not reissue or administrator.email != email:
            raise RuntimeError("An administrator already exists")
        return await accounts.issue_activation(administrator.id)
    if reissue:
        raise RuntimeError("No administrator exists to reissue")
    _, token = await accounts.create(email, full_name, UserRole.ADMINISTRATOR)
    return token
