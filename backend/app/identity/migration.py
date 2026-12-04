from datetime import datetime, timedelta, timezone

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.seed import DEMO_EMAIL
from app.domain.authorization import UserRole
from app.identity.accounts import PASSWORD_MAX_AGE_DAYS, normalize_email
from app.identity.models import IdentityUser
from app.models.user import User


class UserMigrationConflict(Exception):
    pass


async def copy_legacy_users(
    source: AsyncSession, identity: AsyncSession, administrator_email: str
) -> int:
    """Stage legacy accounts; the caller owns both transactions and the cutover."""
    source_db = source.get_bind().engine.url.database
    identity_db = identity.get_bind().engine.url.database
    if not source_db or not identity_db or source_db == identity_db:
        raise UserMigrationConflict("Source and identity databases must be distinct")
    administrator = normalize_email(administrator_email)
    if administrator == DEMO_EMAIL:
        raise UserMigrationConflict("The demo account cannot be the initial administrator")

    await source.execute(text("LOCK TABLE users IN SHARE MODE"))
    await identity.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))
    legacy = (await source.scalars(select(User))).all()
    existing = (await identity.scalars(select(IdentityUser))).all()
    by_id = {user.id: user for user in existing}
    by_email = {user.email: user for user in existing}
    normalized_emails: set[str] = set()
    prepared = []
    for user in legacy:
        email = normalize_email(user.email)
        if email in normalized_emails:
            raise UserMigrationConflict("Legacy emails collide after normalization")
        normalized_emails.add(email)
        if email != DEMO_EMAIL and user.hashed_password is None:
            raise UserMigrationConflict("A legacy account has no password hash")
        if email == administrator and not user.is_active:
            raise UserMigrationConflict("The designated administrator is inactive")
        current = by_id.get(user.id)
        if current is not None:
            expected_hash = None if email == DEMO_EMAIL else user.hashed_password
            expected_active = user.is_active and email != DEMO_EMAIL
            expected_role = (
                UserRole.ADMINISTRATOR if email == administrator else UserRole.DEVELOPER
            )
            if (
                current.email != email
                or current.password_hash != expected_hash
                or current.is_active != expected_active
                or current.role != expected_role
            ):
                raise UserMigrationConflict("An existing identity differs from the legacy account")
            continue
        if email in by_email:
            raise UserMigrationConflict("An email already belongs to a different identity")
        prepared.append((user, email))

    real_accounts = normalized_emails - {DEMO_EMAIL}
    existing_administrator = by_email.get(administrator)
    if real_accounts and administrator not in normalized_emails and (
        existing_administrator is None
        or existing_administrator.role != UserRole.ADMINISTRATOR
        or not existing_administrator.is_active
    ):
        raise UserMigrationConflict("The designated administrator does not exist")

    expired = datetime.now(timezone.utc) - timedelta(days=PASSWORD_MAX_AGE_DAYS)
    for user, email in prepared:
        demo = email == DEMO_EMAIL
        identity.add(IdentityUser(
            id=user.id,
            email=email,
            full_name=user.full_name,
            role=UserRole.ADMINISTRATOR.value if email == administrator else UserRole.DEVELOPER.value,
            is_active=user.is_active and not demo,
            password_hash=None if demo else user.hashed_password,
            password_changed_at=None if demo else expired,
        ))
    await identity.flush()
    return len(prepared)
