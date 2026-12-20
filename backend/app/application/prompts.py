"""Use cases for prompt publishing, versioning and lifecycle."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from app.application.prompt_templates import PromptSectionsValidator, PromptTemplateData, synchronize
from app.domain.prompt_template import template_variables
from app.domain.resource_lifecycle import trash_timestamp


@dataclass(frozen=True)
class Prompt:
    id: UUID
    slug: str
    version: int
    name: str
    description: str | None
    tools: list[str]
    variables: list[str]
    prompt_sections: dict[str, str]
    system_prompt: str
    user_prompt_template: str
    template_content: str
    output_schema_json: dict[str, Any] | None
    is_active: bool
    is_draft: bool
    deleted_at: datetime | None
    created_at: datetime
    updated_at: datetime
    prompt_type: str = "user"


@dataclass(frozen=True)
class PromptVersion:
    version: int
    source_version: int | None
    snapshot: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class PromptNotFound(Exception):
    pass


class PromptInvalid(Exception):
    pass


class PromptConflict(Exception):
    pass


class PromptValidator(PromptSectionsValidator, Protocol):
    def validate_prompt(self, values: dict[str, Any]) -> None: ...


class PromptRepository(Protocol):
    async def list(self) -> list[Prompt]: ...
    async def get(self, item_id: UUID, *, lock: bool = False) -> Prompt | None: ...
    async def version_numbers(self, slug: str) -> tuple[int, int]: ...
    async def version_exists(self, item_id: UUID, version: int) -> bool: ...
    async def versions(self, item_id: UUID) -> list[PromptVersion]: ...
    async def version(self, item_id: UUID, version: int) -> PromptVersion | None: ...
    async def create(self, values: dict[str, Any]) -> Prompt: ...
    async def update(self, item_id: UUID, values: dict[str, Any], source: int) -> Prompt: ...
    async def trash(self, item_id: UUID, deleted_at: datetime) -> None: ...


def prompt_values(prompt: Prompt) -> dict[str, Any]:
    fields = (
        "slug", "version", "name", "description", "tools", "variables", "prompt_sections", "prompt_type",
        "system_prompt", "user_prompt_template", "template_content", "output_schema_json",
        "is_active", "is_draft",
    )
    return {field: getattr(prompt, field) for field in fields}


def validate_publication(values: dict[str, Any]) -> None:
    content = values["system_prompt"] if values["prompt_type"] == "system" else values["user_prompt_template"]
    if not values["is_draft"] and not content.strip():
        raise PromptInvalid("Completa las instrucciones del prompt.")
    missing = set(template_variables(values["user_prompt_template"])) - set(values["variables"])
    if not values["is_draft"] and missing:
        raise PromptInvalid("Declara las variables utilizadas: " + ", ".join(sorted(missing)))


def next_prompt_version(stored: int | None, history: int | None, current: int = 0) -> int:
    return max(stored or 0, history or 0, current) + 1


class PromptService:
    def __init__(self, repository: PromptRepository, validator: PromptValidator):
        self._repository = repository
        self._validator = validator

    async def list(self) -> list[Prompt]:
        return await self._repository.list()

    async def get(self, item_id: UUID, *, lock: bool = False) -> Prompt:
        prompt = await self._repository.get(item_id, lock=lock)
        if prompt is None or prompt.deleted_at is not None:
            raise PromptNotFound("Resource not found")
        return prompt

    async def _next_version(self, slug: str, current: int = 0) -> int:
        stored, history = await self._repository.version_numbers(slug)
        return next_prompt_version(stored, history, current)

    def _prepare(
        self, values: dict[str, Any], *, legacy: bool, infer_variables: bool, documentation: str | None,
    ) -> dict[str, Any]:
        result = synchronize(
            PromptTemplateData(
                values["slug"], values["version"], values["name"], values["description"], values["tools"] or [],
                values["variables"] or [], values["prompt_sections"] or {}, values["system_prompt"],
                values["user_prompt_template"], values["template_content"] or "",
            ),
            self._validator, legacy=legacy, infer_variables=infer_variables, documentation=documentation,
        )
        values = {**values, "name": result.name, "tools": result.tools, "variables": result.variables,
                  "prompt_sections": result.sections, "system_prompt": result.system_prompt,
                  "user_prompt_template": result.user_prompt_template, "template_content": result.content}
        other = result.user_prompt_template if values["prompt_type"] == "system" else result.system_prompt
        if other.strip():
            raise PromptInvalid("Un prompt solo puede contener instrucciones de su propio tipo.")
        self._validator.validate_prompt(values)
        validate_publication(values)
        return values

    async def create(self, values: dict[str, Any], fields_set: set[str]) -> Prompt:
        values = dict(values)
        values["version"] = await self._next_version(values["slug"])
        values = self._prepare(
            values, legacy="prompt_sections" not in fields_set, infer_variables="variables" not in fields_set,
            documentation=values["template_content"],
        )
        return await self._repository.create(values)

    async def update(self, item_id: UUID, changes: dict[str, Any]) -> Prompt:
        prompt = await self.get(item_id, lock=True)
        changes = dict(changes)
        if "prompt_type" in changes and changes["prompt_type"] != prompt.prompt_type:
            raise PromptInvalid("No se puede cambiar el tipo de un prompt existente.")
        changes.setdefault("is_draft", True)
        expected_revision = changes.pop("expected_draft_revision", None)
        expected_published = changes.pop("expected_published_version", None)
        expected = changes.pop("expected_version", None)
        source = changes.pop("source_version", prompt.version)
        changes.pop("version", None)
        if expected is not None and expected != prompt.version:
            raise PromptConflict("El prompt tiene una versión más reciente. Recarga antes de guardar.")
        if not await self._repository.version_exists(item_id, source):
            raise PromptInvalid("La versión de origen no existe.")
        version = await self._next_version(changes.get("slug", prompt.slug), prompt.version)
        values = {**prompt_values(prompt), **changes, "version": version}
        legacy = "prompt_sections" not in changes and bool(
            {"system_prompt", "user_prompt_template", "template_content"} & changes.keys()
        )
        values = self._prepare(
            values, legacy=legacy, infer_variables=legacy and "variables" not in changes,
            documentation=changes.get("template_content"),
        )
        if expected_revision is not None:
            values["expected_draft_revision"] = expected_revision
        if expected_published is not None:
            values["expected_published_version"] = expected_published
        return await self._repository.update(item_id, values, source)

    async def clone(self, item_id: UUID) -> Prompt:
        source = await self.get(item_id, lock=True)
        values = prompt_values(source)
        return await self.create(values, set(values))

    async def versions(self, item_id: UUID) -> list[PromptVersion]:
        await self.get(item_id)
        return await self._repository.versions(item_id)

    async def version(self, item_id: UUID, version: int) -> tuple[Prompt, PromptVersion]:
        prompt = await self.get(item_id)
        stored = await self._repository.version(item_id, version)
        if stored is None:
            raise PromptNotFound("La versión no existe.")
        return prompt, stored

    async def trash(self, item_id: UUID, now: datetime) -> None:
        prompt = await self.get(item_id, lock=True)
        await self._repository.trash(item_id, trash_timestamp(prompt.deleted_at, now))
