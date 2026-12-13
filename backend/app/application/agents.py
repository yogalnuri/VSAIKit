"""Use cases for agent configuration, references and version history."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from app.application.mcp_bindings import MCPBindingRepository, normalize_bindings
from app.application.agent_templates import AgentSectionsValidator, AgentTemplate, prepare_template
from app.domain.agent_template import adapt_legacy_template
from app.domain.resource_lifecycle import trash_timestamp


@dataclass(frozen=True)
class Agent:
    id: UUID
    name: str
    role: str
    description: str | None
    llm_model_id: UUID | None
    prompt_id: UUID | None
    allowed_mcp_ids: list[str]
    mcp_tools_json: dict[str, list[str]]
    requires_approval: bool
    routing_instructions: str
    tools: list[str]
    agent_sections: dict[str, str]
    version: int
    is_draft: bool
    template_content: str
    deleted_at: datetime | None
    created_at: datetime
    updated_at: datetime
    response_template: str = ""
    response_template_name: str = ""


@dataclass(frozen=True)
class AgentVersion:
    version: int
    source_version: int | None
    snapshot: dict[str, Any]
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class ModelReference:
    is_available: bool
    identifier: str = ""


@dataclass(frozen=True)
class PromptReference:
    is_deleted: bool
    is_draft: bool
    is_active: bool


class AgentNotFound(Exception):
    pass


class AgentInvalid(Exception):
    pass


class AgentConflict(Exception):
    pass


class AgentRepository(Protocol):
    async def list(self) -> list[Agent]: ...
    async def get(self, item_id: UUID, *, lock: bool = False) -> Agent | None: ...
    async def model_reference(self, item_id: UUID) -> ModelReference | None: ...
    async def prompt_reference(self, item_id: UUID) -> PromptReference | None: ...
    async def version_exists(self, agent_id: UUID, version: int) -> bool: ...
    async def versions(self, agent_id: UUID) -> list[AgentVersion]: ...
    async def version(self, agent_id: UUID, version: int) -> AgentVersion | None: ...
    async def create(self, values: dict[str, Any]) -> Agent: ...
    async def update(self, item_id: UUID, values: dict[str, Any], version: int, source: int) -> Agent: ...
    async def trash(self, item_id: UUID, deleted_at: datetime) -> None: ...


class AgentService:
    def __init__(self, repository: AgentRepository, bindings: MCPBindingRepository, validator: AgentSectionsValidator):
        self._repository = repository
        self._bindings = bindings
        self._validator = validator

    async def _prepare_template(self, values: dict[str, Any]) -> dict[str, Any]:
        model_id = values.get("llm_model_id")
        model = await self._repository.model_reference(model_id) if model_id else None
        result = prepare_template(AgentTemplate(
            values["name"], values["role"], values.get("description"),
            model.identifier if model else "", values.get("tools") or [],
            values.get("agent_sections") or {}, values.get("template_content") or "",
        ), self._validator)
        return {**values, "agent_sections": result.sections, "template_content": result.content}

    async def list(self) -> list[Agent]:
        return await self._repository.list()

    async def get(self, item_id: UUID, *, lock: bool = False) -> Agent:
        agent = await self._repository.get(item_id, lock=lock)
        if agent is None or agent.deleted_at is not None:
            raise AgentNotFound("Resource not found")
        return agent

    async def validate_references(self, model_id: UUID | None, prompt_id: UUID | None, draft: bool = False) -> None:
        if model_id is None and not draft:
            raise AgentInvalid("Selecciona un modelo.")
        model = await self._repository.model_reference(model_id) if model_id else None
        if model_id is not None and model is None:
            raise AgentInvalid("LLM model does not exist")
        if model is not None and not model.is_available and not draft:
            raise AgentInvalid("Selecciona un modelo disponible en el catálogo.")
        prompt = await self._repository.prompt_reference(prompt_id) if prompt_id else None
        if prompt_id is not None and (prompt is None or prompt.is_deleted):
            raise AgentInvalid("Prompt does not exist")
        if prompt is not None and not draft and (prompt.is_draft or not prompt.is_active):
            raise AgentInvalid("Prompt must be published and active")

    async def create(self, values: dict[str, Any], fields_set: set[str]) -> Agent:
        values = dict(values)
        self._validate_response_template(
            values["role"], values.get("response_template", ""), values.get("response_template_name", ""),
        )
        await self.validate_references(values["llm_model_id"], values["prompt_id"], values["is_draft"])
        ids = values["allowed_mcp_ids"]
        values["mcp_tools_json"] = await normalize_bindings(
            self._bindings, ids, values["mcp_tools_json"] if "mcp_tools_json" in fields_set else None,
            draft=values["is_draft"],
        )
        values["allowed_mcp_ids"] = [str(item) for item in ids]
        if "agent_sections" not in fields_set:
            values["agent_sections"] = adapt_legacy_template(
                values["template_content"], values["role"], values["description"],
            )
        return await self._repository.create(await self._prepare_template(values))

    async def update(self, item_id: UUID, changes: dict[str, Any]) -> Agent:
        agent = await self.get(item_id, lock=True)
        changes = dict(changes)
        changes.setdefault("is_draft", True)
        self._validate_response_template(
            changes.get("role", agent.role), changes.get("response_template", agent.response_template),
            changes.get("response_template_name", agent.response_template_name),
        )
        expected = changes.pop("expected_version", None)
        source = changes.pop("source_version", agent.version)
        if expected is not None and expected != agent.version:
            raise AgentConflict("El agente tiene una versión más reciente. Recarga antes de guardar.")
        if not await self._repository.version_exists(item_id, source):
            raise AgentInvalid("La versión de origen no existe.")
        await self.validate_references(
            changes.get("llm_model_id", agent.llm_model_id), changes.get("prompt_id", agent.prompt_id),
            changes.get("is_draft", agent.is_draft),
        )
        ids = changes.get("allowed_mcp_ids", agent.allowed_mcp_ids)
        changes["mcp_tools_json"] = await normalize_bindings(
            self._bindings, ids, changes.get("mcp_tools_json"), agent.mcp_tools_json,
            draft=changes.get("is_draft", agent.is_draft),
        )
        if "allowed_mcp_ids" in changes:
            changes["allowed_mcp_ids"] = [str(item) for item in changes["allowed_mcp_ids"]]
        if "template_content" in changes and "agent_sections" not in changes:
            changes["agent_sections"] = adapt_legacy_template(
                changes["template_content"], changes.get("role", agent.role),
                changes.get("description", agent.description),
            )
        template_values = {
            "name": agent.name, "role": agent.role, "description": agent.description,
            "llm_model_id": agent.llm_model_id, "tools": agent.tools,
            "agent_sections": agent.agent_sections, "template_content": agent.template_content,
            **changes,
        }
        rendered = await self._prepare_template(template_values)
        changes["agent_sections"] = rendered["agent_sections"]
        changes["template_content"] = rendered["template_content"]
        return await self._repository.update(item_id, changes, agent.version + 1, source)

    @staticmethod
    def _validate_response_template(role: str, template: str, name: str) -> None:
        if template and role != "subagente_tipo_1":
            raise AgentInvalid("La plantilla de respuesta solo se admite en subagentes de tipo 1.")
        if template and (not template.strip() or "\0" in template):
            raise AgentInvalid("La plantilla Markdown no puede estar vacía ni contener caracteres nulos.")
        if bool(template) != bool(name) or (name and (
            not name.lower().endswith(".md") or any(char in name for char in ("/", "\\", "\0"))
        )):
            raise AgentInvalid("La plantilla debe tener un nombre de archivo .md válido.")

    async def versions(self, item_id: UUID) -> list[AgentVersion]:
        await self.get(item_id)
        return await self._repository.versions(item_id)

    async def version(self, item_id: UUID, version: int) -> tuple[Agent, AgentVersion]:
        agent = await self.get(item_id)
        stored = await self._repository.version(item_id, version)
        if stored is None:
            raise AgentNotFound("La versión no existe.")
        return agent, stored

    async def trash(self, item_id: UUID, now: datetime) -> None:
        agent = await self.get(item_id, lock=True)
        await self._repository.trash(item_id, trash_timestamp(agent.deleted_at, now))
