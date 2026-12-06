"""Use cases for managed LLM model configuration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from app.domain.model_catalog import ModelSource


@dataclass(frozen=True)
class ModelConfig:
    id: UUID
    name: str
    provider: str
    model_identifier: str
    temperature: float
    max_tokens: int
    is_default: bool
    catalog_source: str | None
    metadata_json: dict[str, Any]
    endpoints: list[str]
    is_available: bool
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class ModelInput:
    name: str
    provider: str
    model_identifier: str
    temperature: float
    max_tokens: int
    is_default: bool


@dataclass(frozen=True)
class CatalogStatus:
    source: str
    synced_at: datetime | None
    last_error: str | None


@dataclass(frozen=True)
class ModelPage:
    items: list[ModelConfig]
    total: int


class ModelNotFound(Exception):
    pass


class ModelReadOnly(Exception):
    pass


class ModelConflict(Exception):
    pass


class ModelRepository(Protocol):
    async def list(self) -> list[ModelConfig]: ...
    async def page(
        self, page: int, page_size: int, visible_ids: list[UUID] | None,
        source: ModelSource | None, query: str,
    ) -> ModelPage: ...
    async def catalogs(self) -> list[CatalogStatus]: ...
    async def get(self, item_id: UUID) -> ModelConfig | None: ...
    async def create(self, data: ModelInput) -> ModelConfig: ...
    async def update(self, item_id: UUID, changes: dict[str, Any]) -> ModelConfig: ...
    async def delete(self, item_id: UUID) -> None: ...


class ModelGateway(Protocol):
    async def generate(self, model: ModelConfig, messages: list[dict[str, Any]]) -> dict[str, Any]: ...


class ModelService:
    def __init__(self, repository: ModelRepository):
        self._repository = repository

    async def list(self) -> list[ModelConfig]:
        return await self._repository.list()

    async def page(
        self, page: int, page_size: int, visible_ids: list[UUID] | None,
        source: ModelSource | None, query: str,
    ) -> ModelPage:
        return await self._repository.page(page, page_size, visible_ids, source, query)

    async def catalogs(self) -> list[CatalogStatus]:
        return await self._repository.catalogs()

    async def get(self, item_id: UUID) -> ModelConfig:
        model = await self._repository.get(item_id)
        if model is None:
            raise ModelNotFound("Resource not found")
        return model

    async def create(self, data: ModelInput) -> ModelConfig:
        return await self._repository.create(data)

    async def update(self, item_id: UUID, changes: dict[str, Any]) -> ModelConfig:
        model = await self.get(item_id)
        if model.catalog_source and any(
            key in changes and changes[key] != getattr(model, key)
            for key in ("name", "provider", "model_identifier")
        ):
            raise ModelReadOnly("El nombre, proveedor e identificador se gestionan desde el catálogo.")
        return await self._repository.update(item_id, changes)

    async def delete(self, item_id: UUID) -> None:
        await self.get(item_id)
        await self._repository.delete(item_id)

    async def test(self, item_id: UUID, gateway: ModelGateway) -> dict[str, Any]:
        model = await self.get(item_id)
        return await gateway.generate(model, [{"role": "user", "content": "Responde OK"}])
