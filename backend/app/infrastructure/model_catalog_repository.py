"""PostgreSQL adapter for model catalog refreshes."""

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.model_catalogs import CatalogModel
from app.domain.model_catalog import CatalogSource
from app.models import LLMModelCatalog, LLMModelConfig


class SqlAlchemyModelCatalogRepository:
    def __init__(self, session: AsyncSession):
        self._session = session
        self._catalog: LLMModelCatalog | None = None
        self._models: dict[UUID, LLMModelConfig] = {}

    async def _catalog_for_update(self, source: CatalogSource) -> LLMModelCatalog:
        await self._session.execute(
            text("SELECT pg_advisory_xact_lock(7822, hashtext(:source))"), {"source": source.value}
        )
        catalog = await self._session.scalar(select(LLMModelCatalog).where(LLMModelCatalog.source == source))
        if catalog is None:
            catalog = LLMModelCatalog(source=source)
            self._session.add(catalog)
        return catalog

    async def begin_refresh(self, source: CatalogSource) -> list[CatalogModel]:
        self._catalog = await self._catalog_for_update(source)
        models = (await self._session.scalars(select(LLMModelConfig).where(
            LLMModelConfig.provider == source,
        ).order_by(LLMModelConfig.created_at, LLMModelConfig.id))).all()
        self._models = {model.id: model for model in models}
        return [
            CatalogModel(
                model.id, model.name, model.model_identifier, model.max_tokens, model.catalog_source,
                dict(model.metadata_json), list(model.endpoints), model.is_available,
            ) for model in models
        ]

    async def finish_refresh(
        self, source: CatalogSource, payload: dict[str, Any], models: list[CatalogModel]
    ) -> None:
        if self._catalog is None:
            raise RuntimeError("Model catalog refresh was not started")
        self._catalog.payload = payload
        self._catalog.synced_at = datetime.now(timezone.utc)
        self._catalog.last_error = None
        for data in models:
            if data.id is None:
                model = LLMModelConfig(
                    provider=source, name=data.name, model_identifier=data.model_identifier,
                    max_tokens=data.max_tokens,
                )
                self._session.add(model)
            else:
                model = self._models[data.id]
            model.catalog_source = data.catalog_source
            model.name = data.name
            model.model_identifier = data.model_identifier
            model.metadata_json = data.metadata
            model.endpoints = data.endpoints
            model.is_available = data.is_available
        await self._session.flush()

    async def record_error(self, source: CatalogSource, error: str) -> None:
        catalog = await self._catalog_for_update(source)
        catalog.last_error = error
