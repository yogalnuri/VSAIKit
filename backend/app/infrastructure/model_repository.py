"""SQL-backed model configuration repository."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.models import CatalogStatus, ModelConfig, ModelConflict, ModelInput, ModelPage
from app.domain.model_catalog import ModelSource
from app.models import LLMModelCatalog, LLMModelConfig


def _snapshot(model: LLMModelConfig) -> ModelConfig:
    return ModelConfig(
        model.id, model.name, model.provider, model.model_identifier, model.temperature, model.max_tokens,
        model.is_default, model.catalog_source, dict(model.metadata_json), list(model.endpoints),
        model.is_available, model.created_at, model.updated_at,
    )


class SqlAlchemyModelRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def _commit(self) -> None:
        try:
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ModelConflict("Resource conflicts with existing data or is still referenced") from exc

    async def list(self) -> list[ModelConfig]:
        rows = (await self._session.scalars(select(LLMModelConfig).order_by(LLMModelConfig.name, LLMModelConfig.id))).all()
        return [_snapshot(model) for model in rows]

    async def page(
        self, page: int, page_size: int, visible_ids: list[UUID] | None,
        source: ModelSource | None, query: str,
    ) -> ModelPage:
        rows = select(LLMModelConfig)
        count = select(func.count()).select_from(LLMModelConfig)
        if source is not None:
            condition = LLMModelConfig.catalog_source.is_(None) if source == "manual" else LLMModelConfig.catalog_source == source
            rows, count = rows.where(condition), count.where(condition)
        if visible_ids is not None:
            condition = LLMModelConfig.id.in_(visible_ids)
            rows, count = rows.where(condition), count.where(condition)
        if query.strip():
            condition = LLMModelConfig.name.icontains(query.strip(), autoescape=True)
            rows, count = rows.where(condition), count.where(condition)
        total = (await self._session.execute(count)).scalar_one()
        result = (await self._session.scalars(
            rows.order_by(LLMModelConfig.name, LLMModelConfig.id).offset((page - 1) * page_size).limit(page_size)
        )).all()
        return ModelPage([_snapshot(model) for model in result], total)

    async def catalogs(self) -> list[CatalogStatus]:
        rows = (await self._session.scalars(select(LLMModelCatalog).order_by(LLMModelCatalog.source))).all()
        return [CatalogStatus(row.source, row.synced_at, row.last_error) for row in rows]

    async def get(self, item_id: UUID) -> ModelConfig | None:
        model = await self._session.get(LLMModelConfig, item_id)
        return None if model is None else _snapshot(model)

    async def create(self, data: ModelInput) -> ModelConfig:
        model = LLMModelConfig(
            name=data.name, provider=data.provider, model_identifier=data.model_identifier,
            temperature=data.temperature, max_tokens=data.max_tokens, is_default=data.is_default,
        )
        self._session.add(model)
        await self._commit()
        await self._session.refresh(model)
        return _snapshot(model)

    async def update(self, item_id: UUID, changes: dict[str, Any]) -> ModelConfig:
        model = await self._session.get(LLMModelConfig, item_id)
        if model is None:
            raise RuntimeError("Model disappeared during update")
        for key, value in changes.items():
            setattr(model, key, value)
        await self._commit()
        await self._session.refresh(model)
        return _snapshot(model)

    async def delete(self, item_id: UUID) -> None:
        model = await self._session.get(LLMModelConfig, item_id)
        if model is None:
            raise RuntimeError("Model disappeared during deletion")
        await self._session.delete(model)
        await self._commit()
