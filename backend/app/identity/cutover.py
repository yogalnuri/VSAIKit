"""Offline migration from legacy credentials to the identity database."""

import argparse
import asyncio
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.identity.migration import UserMigrationConflict, copy_legacy_users


async def require_matching_cutover(source: AsyncSession, identity: AsyncSession) -> None:
    if not await source.scalar(text("SELECT to_regclass('identity_cutover_state')")):
        raise UserMigrationConflict("The application database has not been migrated")
    if not await identity.scalar(text("SELECT to_regclass('identity_cutover_state')")):
        raise UserMigrationConflict("The identity database has not been migrated")
    app_state = (await source.execute(text(
        "SELECT migration_id, identity_database FROM identity_cutover_state"
    ))).one_or_none()
    identity_state = (await identity.execute(text(
        "SELECT migration_id, source_database FROM identity_cutover_state"
    ))).one_or_none()
    if (
        app_state is None or identity_state is None
        or app_state.migration_id != identity_state.migration_id
        or app_state.identity_database != identity.get_bind().engine.url.database
        or identity_state.source_database != source.get_bind().engine.url.database
    ):
        raise UserMigrationConflict("Application and identity migration markers do not match")


async def cutover(
    source: AsyncSession, identity: AsyncSession, administrator_email: str
) -> int:
    """Migrate while all application instances and workers are stopped.

    The identity commit precedes the source commit. If the latter fails, a
    retry verifies the staged users against the still-intact source data.
    """
    source_db = source.get_bind().engine.url.database
    identity_db = identity.get_bind().engine.url.database
    if not source_db or not identity_db or source_db == identity_db:
        raise UserMigrationConflict("Source and identity databases must be distinct")

    await source.execute(text("LOCK TABLE users, execution_runs IN ACCESS EXCLUSIVE MODE"))
    if await source.scalar(text("SELECT to_regclass('identity_cutover_state')")):
        raise UserMigrationConflict("The application database has already been migrated")

    foreign_keys = (await source.execute(text("""
        SELECT conname, conrelid::regclass::text AS relation,
               pg_get_constraintdef(oid) AS definition
        FROM pg_constraint
        WHERE contype = 'f' AND confrelid = 'users'::regclass
    """))).all()
    if len(foreign_keys) != 1 or (
        foreign_keys[0].relation != "execution_runs"
        or foreign_keys[0].definition != "FOREIGN KEY (user_id) REFERENCES users(id)"
    ):
        raise UserMigrationConflict("Unexpected foreign keys reference legacy users")

    count = await copy_legacy_users(source, identity, administrator_email)
    await identity.execute(text("""
        CREATE TABLE IF NOT EXISTS identity_cutover_state (
            singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
            migration_id uuid NOT NULL,
            source_database text NOT NULL
        )
    """))
    existing = (await identity.execute(text(
        "SELECT migration_id, source_database FROM identity_cutover_state"
    ))).one_or_none()
    if existing is None:
        migration_id = uuid.uuid4()
        await identity.execute(text("""
            INSERT INTO identity_cutover_state (migration_id, source_database)
            VALUES (:migration_id, :source_database)
        """), {"migration_id": migration_id, "source_database": source_db})
    else:
        if existing.source_database != source_db:
            raise UserMigrationConflict("The identity database belongs to another migration")
        migration_id = existing.migration_id
    await identity.commit()

    constraint = source.get_bind().dialect.identifier_preparer.quote(foreign_keys[0].conname)
    await source.execute(text(f"ALTER TABLE execution_runs DROP CONSTRAINT {constraint}"))
    await source.execute(text("ALTER TABLE users ALTER COLUMN hashed_password DROP NOT NULL"))
    await source.execute(text("UPDATE users SET hashed_password = NULL, is_active = false"))
    await source.execute(text("""
        CREATE TABLE identity_cutover_state (
            singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
            migration_id uuid NOT NULL,
            identity_database text NOT NULL
        )
    """))
    await source.execute(text("""
        INSERT INTO identity_cutover_state (migration_id, identity_database)
        VALUES (:migration_id, :identity_database)
    """), {"migration_id": migration_id, "identity_database": identity_db})
    await source.commit()
    return count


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
