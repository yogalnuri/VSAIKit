"""Compatibility entry point for staging legacy users."""

from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.application.user_migration import UserMigrationConflict as UserMigrationConflict
from app.application.user_migration import copy_legacy_users as _copy_legacy_users
from app.composition import user_migration_repository
from app.db.seed import DEMO_EMAIL


async def copy_legacy_users(
    source: AsyncSession, identity: AsyncSession, administrator_email: str
) -> int:
    return await _copy_legacy_users(
        user_migration_repository(source, identity), administrator_email, DEMO_EMAIL,
        lambda: datetime.now(timezone.utc),
    )
