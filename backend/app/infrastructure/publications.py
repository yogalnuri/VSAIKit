"""Shared transactional publication store. Callers validate before writing."""

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi.encoders import jsonable_encoder
from sqlalchemy import inspect, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.publication import NoPublicationDraft, PublicationConflict, check_revision, sanitize_snapshot
from app.models.publication import PublicationState, PublishedSnapshot


def row_snapshot(row: Any) -> dict[str, Any]:
    return jsonable_encoder({column.key: getattr(row, column.key) for column in inspect(type(row)).columns})


def apply_snapshot(row: Any, values: dict[str, Any]) -> None:
    columns = {column.key: column for column in inspect(type(row)).columns}
    for key, value in values.items():
        if key not in columns or key in ("id", "created_at", "updated_at", "deleted_at"):
            continue
        if value is not None and columns[key].type.python_type is UUID:
            value = UUID(str(value))
        setattr(row, key, deepcopy(value))


class PublicationStore:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def lock_resource(self, model: Any, resource_id: UUID) -> Any:
        return await self.session.scalar(select(model).where(model.id == resource_id)
                                         .with_for_update().execution_options(populate_existing=True))

    async def find(self, kind: str, resource_id: UUID, *, lock: bool = False) -> PublicationState | None:
        if lock:
            # También serializa la creación inicial del estado y los ámbitos RAG vacíos.
            await self.session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                                       {"key": f"publication:{kind}:{resource_id}"})
        query = select(PublicationState).where(
            PublicationState.kind == kind, PublicationState.resource_id == resource_id,
        ).execution_options(populate_existing=True)
        if lock:
            query = query.with_for_update()
        return await self.session.scalar(query)

    async def baseline(self, kind: str, row: Any, snapshot: dict[str, Any] | None = None) -> PublicationState:
        state = await self.find(kind, row.id, lock=True)
        if state is not None:
            return state
        snapshot = snapshot if snapshot is not None else row_snapshot(row)
        if kind == "agents" and "skill_ids" not in snapshot:
            snapshot["skill_ids"] = await self.agent_skill_ids(row.id)
        version = getattr(row, "version", 1)
        draft = getattr(row, "is_draft", False)
        state = PublicationState(kind=kind, resource_id=row.id,
                                 published_version=None if draft else version)
        self.session.add(state)
        if draft:
            state.draft_version = version
            state.draft_revision = 1
            state.draft_snapshot = snapshot
        else:
            self.session.add(PublishedSnapshot(
                kind=kind, resource_id=row.id, version=version,
                published_at=row.updated_at, snapshot=snapshot,
            ))
        await self.session.flush()
        return state

    async def working(self, kind: str, row: Any) -> Any:
        state = await self.find(kind, row.id)
        if state is None or state.draft_snapshot is None:
            return row
        clone = type(row)()
        values = row_snapshot(row)
        values.update(state.draft_snapshot)
        apply_snapshot(clone, values)
        for key in ("id", "created_at", "updated_at", "deleted_at"):
            if hasattr(row, key):
                setattr(clone, key, getattr(row, key))
        # Legacy optimistic versions refer to the active row, not draft revisions.
        if hasattr(row, "version"):
            clone.version = row.version
        return clone

    async def save(self, kind: str, row: Any, values: dict[str, Any], *,
                   draft: bool, expected: int | None = None,
                   expected_published: int | None = None) -> dict[str, Any]:
        state = await self.baseline(kind, row)
        check_revision(state.draft_revision, expected)
        if expected_published is not None and (state.published_version or 0) != expected_published:
            raise PublicationConflict("La versión publicada ha cambiado; recarga antes de guardar o publicar.")
        snapshot = deepcopy(state.draft_snapshot or row_snapshot(row))
        if kind == "agents" and "skill_ids" not in snapshot:
            snapshot["skill_ids"] = await self.agent_skill_ids(row.id)
        snapshot.update(jsonable_encoder(values))
        version = state.draft_version or (state.published_version or 0) + 1
        snapshot.update(is_draft=draft)
        if hasattr(row, "version"):
            snapshot["version"] = version
        if draft:
            state.draft_snapshot = snapshot
            state.draft_version = version
            state.draft_revision = (state.draft_revision or 0) + 1
        else:
            apply_snapshot(row, snapshot)
            self.publish_state(state, snapshot, version)
        await self.session.flush()
        return snapshot

    async def agent_skill_ids(self, agent_id: UUID) -> list[str]:
        from app.models.skill import AgentSkill
        return [str(item) for item in (await self.session.scalars(
            select(AgentSkill.skill_id).where(AgentSkill.agent_id == agent_id).order_by(AgentSkill.skill_id)
        )).all()]

    def publish_state(self, state: PublicationState, snapshot: dict[str, Any], version: int) -> None:
        self.session.add(PublishedSnapshot(
            kind=state.kind, resource_id=state.resource_id, version=version,
            published_at=datetime.now(timezone.utc), snapshot=deepcopy(snapshot),
        ))
        state.published_version = version
        state.draft_version = state.draft_revision = state.draft_snapshot = None

    async def require_draft(self, kind: str, resource_id: UUID, expected: int) -> PublicationState:
        state = await self.find(kind, resource_id, lock=True)
        if state is None or state.draft_snapshot is None:
            raise NoPublicationDraft("No staged draft to publish")
        check_revision(state.draft_revision, expected)
        return state

    async def status(self, kind: str, resource_id: UUID) -> dict[str, Any]:
        state = await self.find(kind, resource_id)
        return {
            "published_version": state.published_version if state else None,
            "draft_version": state.draft_version if state else None,
            "draft_revision": state.draft_revision if state else None,
            "snapshot": sanitize_snapshot(kind, state.draft_snapshot) if state else None,
        }

    async def versions(self, kind: str, resource_id: UUID) -> list[dict[str, Any]]:
        rows = (await self.session.scalars(select(PublishedSnapshot).where(
            PublishedSnapshot.kind == kind, PublishedSnapshot.resource_id == resource_id,
        ).order_by(PublishedSnapshot.version.desc()))).all()
        return [{"version": row.version, "published_at": row.published_at,
                 "snapshot": sanitize_snapshot(kind, row.snapshot)} for row in rows]
