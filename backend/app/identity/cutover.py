"""Offline migration from legacy credentials to the identity database."""

import argparse
import asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.cutover import cutover as _cutover
from app.application.cutover import require_matching_cutover as _require_matching_cutover
from app.composition import cutover_repository
from app.identity.migration import UserMigrationConflict as UserMigrationConflict
from app.identity.migration import copy_legacy_users as copy_legacy_users


async def require_matching_cutover(source: AsyncSession, identity: AsyncSession) -> None:
    await _require_matching_cutover(cutover_repository(source, identity))


async def cutover(
    source: AsyncSession, identity: AsyncSession, administrator_email: str
) -> int:
    """Migrate while all application instances and workers are stopped.

    The identity commit precedes the source commit. If the latter fails, a
    retry verifies the staged users against the still-intact source data.
    """
    return await _cutover(cutover_repository(source, identity), administrator_email)


async def run(administrator_email: str) -> int:
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.core.config import settings
    from app.db.session import engine as application_engine
    from app.identity.session import create_identity_engine

    if settings.IDENTITY_ENABLED:
        raise RuntimeError("Run the cutover with IDENTITY_ENABLED=false")
    identity_engine = create_identity_engine()
    try:
        sources = async_sessionmaker(application_engine, expire_on_commit=False)
        identities = async_sessionmaker(identity_engine, expire_on_commit=False)
        async with sources() as source, identities() as identity:
            return await cutover(source, identity, administrator_email)
    finally:
        await identity_engine.dispose()
        await application_engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--administrator-email", required=True)
    parser.add_argument(
        "--offline", action="store_true", required=True,
        help="Confirm that every backend instance and worker has been stopped",
    )
    parser.add_argument(
        "--backup-confirmed", action="store_true", required=True,
        help="Confirm that both databases have restorable backups",
    )
    args = parser.parse_args()
    count = asyncio.run(run(args.administrator_email))
    print(f"Migrated {count} legacy accounts. Start the application in identity mode.")


if __name__ == "__main__":
    main()
