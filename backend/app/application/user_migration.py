"""Plan the offline migration of legacy accounts without owning transactions."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID

from app.application.accounts import PASSWORD_MAX_AGE_DAYS, normalize_email
from app.domain.authorization import UserRole


class UserMigrationConflict(Exception):
    pass


@dataclass(frozen=True)
class LegacyUser:
    id: UUID
    email: str
    full_name: str | None
    is_active: bool
    password_hash: str | None = field(repr=False)


@dataclass(frozen=True)
class MigratedUser:
    id: UUID
    email: str
    full_name: str | None
    role: UserRole
    is_active: bool
    password_hash: str | None = field(repr=False)
    password_changed_at: datetime | None


class UserMigrationRepository(Protocol):
    def database_names(self) -> tuple[str | None, str | None]: ...
    async def lock_users(self) -> None: ...
    async def legacy_users(self) -> list[LegacyUser]: ...
    async def identity_users(self) -> list[MigratedUser]: ...
    def add_identity(self, user: MigratedUser) -> None: ...
    async def flush(self) -> None: ...


async def copy_legacy_users(
    repository: UserMigrationRepository, administrator_email: str, demo_email: str,
    now: Callable[[], datetime],
) -> int:
    source_db, identity_db = repository.database_names()
    if not source_db or not identity_db or source_db == identity_db:
        raise UserMigrationConflict("Source and identity databases must be distinct")
    administrator = normalize_email(administrator_email)
    if administrator == demo_email:
        raise UserMigrationConflict("The demo account cannot be the initial administrator")

    await repository.lock_users()
    legacy = await repository.legacy_users()
    existing = await repository.identity_users()
    by_id = {user.id: user for user in existing}
    by_email = {user.email: user for user in existing}
    normalized_emails: set[str] = set()
    prepared: list[tuple[LegacyUser, str]] = []
    for user in legacy:
        email = normalize_email(user.email)
        if email in normalized_emails:
            raise UserMigrationConflict("Legacy emails collide after normalization")
        normalized_emails.add(email)
        if email != demo_email and user.password_hash is None:
            raise UserMigrationConflict("A legacy account has no password hash")
        if email == administrator and not user.is_active:
            raise UserMigrationConflict("The designated administrator is inactive")
        current = by_id.get(user.id)
        if current is not None:
            expected_hash = None if email == demo_email else user.password_hash
            expected_active = user.is_active and email != demo_email
            expected_role = UserRole.ADMINISTRATOR if email == administrator else UserRole.DEVELOPER
            if (
                current.email != email or current.password_hash != expected_hash
                or current.is_active != expected_active or current.role != expected_role
            ):
                raise UserMigrationConflict("An existing identity differs from the legacy account")
            continue
        if email in by_email:
            raise UserMigrationConflict("An email already belongs to a different identity")
        prepared.append((user, email))

    existing_administrator = by_email.get(administrator)
    if normalized_emails - {demo_email} and administrator not in normalized_emails and (
        existing_administrator is None or existing_administrator.role != UserRole.ADMINISTRATOR
        or not existing_administrator.is_active
    ):
        raise UserMigrationConflict("The designated administrator does not exist")

    expired = now() - timedelta(days=PASSWORD_MAX_AGE_DAYS)
    for user, email in prepared:
        demo = email == demo_email
        repository.add_identity(MigratedUser(
            id=user.id, email=email, full_name=user.full_name,
            role=UserRole.ADMINISTRATOR if email == administrator else UserRole.DEVELOPER,
            is_active=user.is_active and not demo,
            password_hash=None if demo else user.password_hash,
            password_changed_at=None if demo else expired,
        ))
    await repository.flush()
    return len(prepared)
