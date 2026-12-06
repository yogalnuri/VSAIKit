"""PostgreSQL adapter for the explicit offline identity cutover."""

from collections.abc import Awaitable, Callable

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.cutover import CutoverMarker, ForeignKey


class SqlAlchemyCutoverRepository:
    def __init__(
        self, source: AsyncSession, identity: AsyncSession,
        copy_users: Callable[[str], Awaitable[int]],
    ):
        self._source = source
        self._identity = identity
        self._copy_users = copy_users

    def database_names(self) -> tuple[str | None, str | None]:
        return (
            self._source.get_bind().engine.url.database,
            self._identity.get_bind().engine.url.database,
        )

    async def source_marker_exists(self) -> bool:
        return bool(await self._source.scalar(text("SELECT to_regclass('identity_cutover_state')")))

    async def identity_marker_exists(self) -> bool:
        return bool(await self._identity.scalar(text("SELECT to_regclass('identity_cutover_state')")))

    async def source_marker(self) -> CutoverMarker | None:
        row = (await self._source.execute(text(
            "SELECT migration_id, identity_database FROM identity_cutover_state"
        ))).one_or_none()
        return None if row is None else CutoverMarker(row.migration_id, row.identity_database)

    async def identity_marker(self) -> CutoverMarker | None:
        row = (await self._identity.execute(text(
            "SELECT migration_id, source_database FROM identity_cutover_state"
        ))).one_or_none()
        return None if row is None else CutoverMarker(row.migration_id, row.source_database)

    async def lock_source(self) -> None:
        await self._source.execute(text("LOCK TABLE users, execution_runs IN ACCESS EXCLUSIVE MODE"))

    async def source_user_foreign_keys(self) -> list[ForeignKey]:
        rows = (await self._source.execute(text("""
            SELECT conname, conrelid::regclass::text AS relation,
                   pg_get_constraintdef(oid) AS definition
            FROM pg_constraint
            WHERE contype = 'f' AND confrelid = 'users'::regclass
        """))).all()
        return [ForeignKey(row.conname, row.relation, row.definition) for row in rows]

    async def copy_users(self, administrator_email: str) -> int:
        return await self._copy_users(administrator_email)

    async def ensure_identity_marker_table(self) -> None:
        await self._identity.execute(text("""
            CREATE TABLE IF NOT EXISTS identity_cutover_state (
                singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
                migration_id uuid NOT NULL,
                source_database text NOT NULL
            )
        """))

    async def insert_identity_marker(self, marker: CutoverMarker) -> None:
        await self._identity.execute(text("""
            INSERT INTO identity_cutover_state (migration_id, source_database)
            VALUES (:migration_id, :source_database)
        """), {"migration_id": marker.migration_id, "source_database": marker.peer_database})

    async def commit_identity(self) -> None:
        await self._identity.commit()

    async def finalize_source(self, foreign_key: str, marker: CutoverMarker) -> None:
        constraint = self._source.get_bind().dialect.identifier_preparer.quote(foreign_key)
        await self._source.execute(text(f"ALTER TABLE execution_runs DROP CONSTRAINT {constraint}"))
        await self._source.execute(text("ALTER TABLE users ALTER COLUMN hashed_password DROP NOT NULL"))
        await self._source.execute(text("UPDATE users SET hashed_password = NULL, is_active = false"))
        await self._source.execute(text("""
            CREATE TABLE identity_cutover_state (
                singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
                migration_id uuid NOT NULL,
                identity_database text NOT NULL
            )
        """))
        await self._source.execute(text("""
            INSERT INTO identity_cutover_state (migration_id, identity_database)
            VALUES (:migration_id, :identity_database)
        """), {"migration_id": marker.migration_id, "identity_database": marker.peer_database})

    async def commit_source(self) -> None:
        await self._source.commit()
