"""Use case for explicitly refreshing a model provider's catalog."""

from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from app.domain.model_catalog import CatalogSource, ModelCatalogReader, catalog_endpoints, catalog_presentation


@dataclass
class CatalogModel:
    id: UUID | None
    name: str
    model_identifier: str
    max_tokens: int
    catalog_source: str | None
    metadata: dict[str, Any]
    endpoints: list[str]
    is_available: bool


class ModelCatalogRepository(Protocol):
    async def begin_refresh(self, source: CatalogSource) -> list[CatalogModel]: ...

    async def finish_refresh(
        self, source: CatalogSource, payload: dict[str, Any], models: list[CatalogModel]
    ) -> None: ...


async def refresh_catalog(
    repository: ModelCatalogRepository, source: CatalogSource, reader: ModelCatalogReader
) -> int:
    """Stage catalog changes in the caller's transaction; never refresh implicitly."""
    payload, entries = await reader.read(source)
    models = await repository.begin_refresh(source)
    for model in models:
        if model.catalog_source == source:
            model.is_available = False
    available_identifiers: set[str] = set()
    for entry in entries:
        catalog_presentation(entry.metadata, source.value)
        endpoints = catalog_endpoints(entry.metadata)
        identifiers = {entry.model_identifier}
        if source == CatalogSource.OLLAMA:
            identifiers.add("ollama/" + entry.external_id)
        available_identifiers.update(identifiers)
        candidates = [model for model in models if model.model_identifier in identifiers]
        model = next((model for model in candidates if model.catalog_source == source), None)
        if model is None:
            model = next(iter(candidates), None)
        if model is None:
            model = CatalogModel(None, entry.name, entry.model_identifier, entry.max_tokens, None, {}, [], True)
            models.append(model)
        model.catalog_source = source
        model.name = entry.name
        model.model_identifier = entry.model_identifier
        model.metadata = entry.metadata
        model.endpoints = endpoints
        model.is_available = True
    for model in models:
        if model.catalog_source is None:
            model.is_available = model.model_identifier in available_identifiers
    await repository.finish_refresh(source, payload, models)
    return len(entries)
