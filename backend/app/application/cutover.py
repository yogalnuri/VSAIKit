"""Offline identity cutover orchestration and marker validation."""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID, uuid4

from app.application.user_migration import UserMigrationConflict


@dataclass(frozen=True)
class CutoverMarker:
    migration_id: UUID
    peer_database: str


@dataclass(frozen=True)
class ForeignKey:
    name: str
    relation: str
    definition: str


class CutoverRepository(Protocol):
    def database_names(self) -> tuple[str | None, str | None]: ...
    async def source_marker_exists(self) -> bool: ...
    async def identity_marker_exists(self) -> bool: ...
    async def source_marker(self) -> CutoverMarker | None: ...
    async def identity_marker(self) -> CutoverMarker | None: ...
    async def lock_source(self) -> None: ...
    async def source_user_foreign_keys(self) -> list[ForeignKey]: ...
    async def copy_users(self, administrator_email: str) -> int: ...
    async def ensure_identity_marker_table(self) -> None: ...
    async def insert_identity_marker(self, marker: CutoverMarker) -> None: ...
    async def commit_identity(self) -> None: ...
    async def finalize_source(self, foreign_key: str, marker: CutoverMarker) -> None: ...
    async def commit_source(self) -> None: ...


async def require_matching_cutover(repository: CutoverRepository) -> None:
    if not await repository.source_marker_exists():
        raise UserMigrationConflict("The application database has not been migrated")
    if not await repository.identity_marker_exists():
        raise UserMigrationConflict("The identity database has not been migrated")
    source_marker = await repository.source_marker()
    identity_marker = await repository.identity_marker()
    source_db, identity_db = repository.database_names()
    if (
        source_marker is None or identity_marker is None
        or source_marker.migration_id != identity_marker.migration_id
        or source_marker.peer_database != identity_db
        or identity_marker.peer_database != source_db
    ):
        raise UserMigrationConflict("Application and identity migration markers do not match")


async def cutover(repository: CutoverRepository, administrator_email: str) -> int:
    source_db, identity_db = repository.database_names()
    if not source_db or not identity_db or source_db == identity_db:
        raise UserMigrationConflict("Source and identity databases must be distinct")
    await repository.lock_source()
    if await repository.source_marker_exists():
        raise UserMigrationConflict("The application database has already been migrated")
    keys = await repository.source_user_foreign_keys()
    if len(keys) != 1 or (
        keys[0].relation != "execution_runs"
        or keys[0].definition != "FOREIGN KEY (user_id) REFERENCES users(id)"
    ):
        raise UserMigrationConflict("Unexpected foreign keys reference legacy users")

    count = await repository.copy_users(administrator_email)
    await repository.ensure_identity_marker_table()
    existing = await repository.identity_marker()
    if existing is None:
        migration_id = uuid4()
        await repository.insert_identity_marker(CutoverMarker(migration_id, source_db))
    else:
        if existing.peer_database != source_db:
            raise UserMigrationConflict("The identity database belongs to another migration")
        migration_id = existing.migration_id
    await repository.commit_identity()
    await repository.finalize_source(keys[0].name, CutoverMarker(migration_id, identity_db))
    await repository.commit_source()
    return count
