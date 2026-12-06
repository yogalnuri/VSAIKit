"""Compatibility facade for identity account use cases."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.application.accounts import (
    ACTIVATION_LIFETIME as ACTIVATION_LIFETIME,
    LOCKOUT_DURATION as LOCKOUT_DURATION,
    MAX_FAILED_ATTEMPTS as MAX_FAILED_ATTEMPTS,
    PASSWORD_MAX_AGE_DAYS as PASSWORD_MAX_AGE_DAYS,
    AccountError as AccountError,
    PasswordExpired as PasswordExpired,
    normalize_email as normalize_email,
    token_digest as _token_digest,
)
from app.composition import account_service
from app.domain.authorization import UserRole
from app.identity.models import IdentityUser


async def create_account(
    session: AsyncSession, email: str, full_name: str | None, role: UserRole
) -> tuple[IdentityUser, str]:
    service, repository = account_service(session)
    user, token = await service.create(email, full_name, role)
    return repository.loaded_user(user.id), token


async def issue_activation(session: AsyncSession, user: IdentityUser) -> str:
    service, _ = account_service(session)
    return await service.issue_activation(user.id)


async def activate(
    session: AsyncSession, token: str, password: str, expected_email: str | None = None
) -> IdentityUser:
    service, repository = account_service(session)
    user = await service.activate(token, password, expected_email)
    return repository.loaded_user(user.id)


async def verify_credentials(session: AsyncSession, email: str, password: str) -> IdentityUser:
    service, repository = account_service(session)
    user = await service.verify_credentials(email, password)
    return repository.loaded_user(user.id)


async def authenticate(session: AsyncSession, email: str, password: str) -> IdentityUser:
    service, repository = account_service(session)
    user = await service.authenticate(email, password)
    return repository.loaded_user(user.id)


async def change_password(
    session: AsyncSession, user_id: UUID, current_password: str, new_password: str
) -> None:
    service, _ = account_service(session)
    await service.change_password(user_id, current_password, new_password)
