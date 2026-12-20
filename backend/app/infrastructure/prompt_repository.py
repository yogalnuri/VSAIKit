"""SQL-backed prompt configuration and version repository."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.prompts import Prompt, PromptConflict, PromptInvalid, PromptVersion as PromptVersionData
from app.infrastructure.prompt_templates import snapshot_prompt
from app.models import PromptTemplate, PromptVersion
from app.schemas.configuration import PromptCreate, PromptSections
from app.infrastructure.publications import PublicationStore


def _snapshot(prompt: PromptTemplate) -> Prompt:
    return Prompt(
        prompt.id, prompt.slug, prompt.version, prompt.name, prompt.description,
        list(prompt.tools), list(prompt.variables), dict(prompt.prompt_sections), prompt.system_prompt,
        prompt.user_prompt_template, prompt.template_content, prompt.output_schema_json,
        prompt.is_active, prompt.is_draft, prompt.deleted_at, prompt.created_at, prompt.updated_at,
        prompt.prompt_type,
    )


def _version(item: PromptVersion) -> PromptVersionData:
    return PromptVersionData(item.version, item.source_version, item.snapshot, item.created_at, item.updated_at)


class PydanticPromptValidator:
    def validate(self, sections: dict[str, str]) -> dict[str, str]:
        try:
            return PromptSections.model_validate(sections).model_dump()
        except ValidationError as exc:
            raise PromptInvalid("El contenido o los metadatos del prompt no son válidos.") from exc

    def validate_prompt(self, values: dict[str, Any]) -> None:
        try:
            PromptCreate.model_validate(values)
        except ValidationError as exc:
            raise PromptInvalid("El contenido o los metadatos del prompt no son válidos.") from exc


class SqlAlchemyPromptRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def _commit(self) -> None:
        try:
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise PromptConflict("Resource conflicts with existing data or is still referenced") from exc

    async def list(self) -> list[Prompt]:
        rows = (await self._session.scalars(select(PromptTemplate).where(
            PromptTemplate.deleted_at.is_(None)
        ).order_by(PromptTemplate.slug, PromptTemplate.version))).all()
        return [_snapshot(row) for row in rows]

    async def get(self, item_id: UUID, *, lock: bool = False) -> Prompt | None:
        if lock:
            item = await self._session.scalar(
                select(PromptTemplate).where(PromptTemplate.id == item_id, PromptTemplate.deleted_at.is_(None))
                .with_for_update().execution_options(populate_existing=True)
            )
        else:
            item = await self._session.get(PromptTemplate, item_id)
        if item is not None and lock:
            item = await PublicationStore(self._session).working("prompts", item)
        return None if item is None else _snapshot(item)

    async def version_numbers(self, slug: str) -> tuple[int, int]:
        await self._session.execute(text("SELECT pg_advisory_xact_lock(7821, hashtext(:slug))"), {"slug": slug})
        stored = await self._session.scalar(select(func.max(PromptTemplate.version)).where(PromptTemplate.slug == slug))
        history = await self._session.scalar(select(func.max(PromptVersion.version)).where(PromptVersion.slug == slug))
        return stored or 0, history or 0

    async def version_exists(self, item_id: UUID, version: int) -> bool:
        state = await PublicationStore(self._session).find("prompts", item_id)
        if state and version in (state.draft_version, state.published_version):
            return True
        return await self._session.scalar(select(PromptVersion.id).where(
            PromptVersion.prompt_id == item_id, PromptVersion.version == version,
        )) is not None

    async def versions(self, item_id: UUID) -> list[PromptVersionData]:
        rows = (await self._session.scalars(select(PromptVersion).where(
            PromptVersion.prompt_id == item_id
        ).order_by(PromptVersion.version.desc()))).all()
        return [_version(item) for item in rows]

    async def version(self, item_id: UUID, version: int) -> PromptVersionData | None:
        item = await self._session.scalar(select(PromptVersion).where(
            PromptVersion.prompt_id == item_id, PromptVersion.version == version,
        ))
        return None if item is None else _version(item)

    async def create(self, values: dict[str, Any]) -> Prompt:
        prompt = PromptTemplate(**values)
        self._session.add(prompt)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            raise PromptConflict("Resource conflicts with existing data or is still referenced") from exc
        await self._session.refresh(prompt)
        await PublicationStore(self._session).baseline("prompts", prompt)
        if not prompt.is_draft:
            snapshot_prompt(self._session, prompt)
        await self._commit()
        await self._session.refresh(prompt)
        return _snapshot(prompt)

    async def update(self, item_id: UUID, values: dict[str, Any], source: int) -> Prompt:
        prompt = await self._session.get(PromptTemplate, item_id)
        if prompt is None:
            raise RuntimeError("Prompt disappeared during update")
        expected = values.pop("expected_draft_revision", None)
        expected_published = values.pop("expected_published_version", None)
        result = await PublicationStore(self._session).save(
            "prompts", prompt, values, draft=values.get("is_draft", True), expected=expected,
            expected_published=expected_published,
        )
        if not result["is_draft"] and await self._session.scalar(select(PromptVersion.id).where(
            PromptVersion.prompt_id == item_id, PromptVersion.version == prompt.version,
        )) is None:
            snapshot_prompt(self._session, prompt, source if source < prompt.version else None)
        await self._commit()
        await self._session.refresh(prompt)
        if result["is_draft"]:
            prompt = await PublicationStore(self._session).working("prompts", prompt)
            prompt.version = result["version"]
        return _snapshot(prompt)

    async def trash(self, item_id: UUID, deleted_at: datetime) -> None:
        prompt = await self._session.get(PromptTemplate, item_id)
        if prompt is None:
            raise RuntimeError("Prompt disappeared during deletion")
        prompt.deleted_at = deleted_at
        await self._commit()
