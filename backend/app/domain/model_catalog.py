from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal, Protocol


class CatalogSource(StrEnum):
    OPENROUTER = "openrouter"
    OLLAMA = "ollama"
    LMSTUDIO = "lmstudio"


ModelSource = CatalogSource | Literal["manual"]


class ModelCatalogError(Exception):
    """A model inventory could not be retrieved or validated."""

    def __init__(self, message: str, http_status: int | None = None):
        super().__init__(message)
        self.http_status = http_status


@dataclass(frozen=True)
class CatalogEntry:
    external_id: str
    model_identifier: str
    metadata: dict[str, Any]
    name: str
    max_tokens: int = 4096


@dataclass(frozen=True)
class CatalogPresentation:
    publisher: str
    modality: str | None
    max_completion_tokens: int | None
    context_length: int | None
    description: str | None


class ModelCatalogReader(Protocol):
    async def read(self, source: CatalogSource) -> tuple[dict[str, Any], list[CatalogEntry]]: ...


def catalog_objects(payload: dict[str, Any], key: str) -> list[dict[str, Any]]:
    items = payload.get(key)
    if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
        raise ModelCatalogError(f"Invalid model inventory: expected an array of objects in {key}")
    return items


def catalog_identifier(item: dict[str, Any], key: str) -> str:
    identifier = item.get(key)
    if not isinstance(identifier, str) or not identifier.strip() or len(identifier) > 900:
        raise ModelCatalogError(f"Invalid model inventory: missing or invalid {key}")
    return identifier


def catalog_name(item: dict[str, Any], key: str) -> str:
    name = item.get(key)
    if not isinstance(name, str) or not name.strip() or len(name) > 1024:
        raise ModelCatalogError(f"Invalid model inventory: missing or invalid {key}")
    return name


def _metadata_text(item: dict[str, Any], key: str) -> str | None:
    value = item.get(key)
    if value is not None and not isinstance(value, str):
        raise ModelCatalogError(f"Invalid model metadata: {key} must be text")
    return value


def _metadata_object(item: dict[str, Any], key: str) -> dict[str, Any]:
    value = item.get(key)
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ModelCatalogError(f"Invalid model metadata: {key} must be an object")
    return value


def _metadata_limit(value: Any, key: str) -> int | None:
    if value is not None and (type(value) is not int or value < 0):
        raise ModelCatalogError(f"Invalid model metadata: {key} must be a non-negative integer")
    return value


def catalog_presentation(metadata: dict[str, Any], provider: str) -> CatalogPresentation:
    identifier = _metadata_text(metadata, "id")
    publisher = identifier.split("/", 1)[0] if identifier else _metadata_text(metadata, "publisher") or provider
    architecture = _metadata_object(metadata, "architecture") if provider == "openrouter" else {}
    top_provider = _metadata_object(metadata, "top_provider")
    context = metadata.get("context_length", metadata.get("max_context_length"))
    return CatalogPresentation(
        publisher=publisher,
        modality=_metadata_text(architecture, "modality"),
        max_completion_tokens=_metadata_limit(top_provider.get("max_completion_tokens"), "max_completion_tokens"),
        context_length=_metadata_limit(context, "context_length"),
        description=_metadata_text(metadata, "description"),
    )


def catalog_endpoints(metadata: dict[str, Any]) -> list[str]:
    endpoints = metadata.get("endpoints")
    if endpoints is None:
        return []
    if not isinstance(endpoints, list) or any(not isinstance(value, str) or not value for value in endpoints):
        raise ModelCatalogError("Invalid model metadata: endpoints must be an array of non-empty paths")
    return list(endpoints)


def openrouter_entries(payload: dict[str, Any]) -> list[CatalogEntry]:
    entries = []
    for item in catalog_objects(payload, "data"):
        identifier = catalog_identifier(item, "id")
        provider = item.get("top_provider")
        if provider is not None and not isinstance(provider, dict):
            raise ModelCatalogError("Invalid model provider metadata")
        limit = provider.get("max_completion_tokens") if provider else None
        if limit is not None and (type(limit) is not int or limit < 1):
            raise ModelCatalogError("Invalid model completion token limit")
        entries.append(CatalogEntry(
            external_id=identifier, model_identifier="openrouter/" + identifier,
            metadata=item, name=catalog_name(item, "name"), max_tokens=min(4096, limit) if limit else 4096,
        ))
    if len({entry.external_id for entry in entries}) != len(entries):
        raise ModelCatalogError("Model inventory contains duplicate identifiers")
    return entries
