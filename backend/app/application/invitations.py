"""Invitation preparation, transaction boundary and delivery sequencing."""

from collections.abc import Awaitable, Callable
from typing import Protocol
from uuid import UUID

from app.application.accounts import Account, AccountService
from app.application.identity_management import IdentityManagement, require_admin
from app.domain.authorization import UserRole


class InvitationDeliveryError(Exception):
    pass


class InvitationConfigurationError(InvitationDeliveryError):
    pass


class InvitationUnconfirmedError(InvitationDeliveryError):
    pass


class InvitationDelivery(Protocol):
    def validate_configuration(self) -> None: ...
    async def send(self, email: str, token: str) -> None: ...


class InvitationService:
    def __init__(
        self, accounts: AccountService, identity: IdentityManagement, delivery: InvitationDelivery,
        commit: Callable[[], Awaitable[None]],
    ):
        self._accounts, self._identity, self._delivery, self._commit = accounts, identity, delivery, commit

    def _prepare(self, role: UserRole) -> None:
        require_admin(role)
        try:
            self._delivery.validate_configuration()
        except InvitationDeliveryError as exc:
            raise InvitationConfigurationError() from exc

    async def _send(self, email: str, token: str) -> None:
        try:
            await self._delivery.send(email, token)
        except InvitationDeliveryError as exc:
            raise InvitationUnconfirmedError() from exc

    async def create(self, role: UserRole, email: str, full_name: str | None, target_role: UserRole) -> Account:
        self._prepare(role)
        user, token = await self._accounts.create(email, full_name, target_role)
        await self._commit()
        await self._send(user.email, token)
        return user

    async def reissue(self, role: UserRole, user_id: UUID) -> None:
        self._prepare(role)
        user = await self._identity.require_user(user_id)
        token = await self._accounts.issue_activation(user_id)
        await self._commit()
        await self._send(user.email, token)
