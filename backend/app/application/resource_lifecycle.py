"""Expiration of soft-deleted configuration resources."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.application.agent_templates import AgentSectionsValidator, AgentTemplate, prepare_template
from app.domain.resource_lifecycle import RETENTION


@dataclass(frozen=True)
class AffectedAgent:
    id: UUID
    version: int
    template: AgentTemplate


class ExpiredResourceRepository(Protocol):
    async def detach_projects(self, cutoff: datetime) -> None: ...
    async def delete_agents(self, cutoff: datetime) -> None: ...
    async def agents_with_expired_prompts(self, cutoff: datetime) -> list[AffectedAgent]: ...
    async def invalidate_agent(
        self, agent_id: UUID, source_version: int, next_version: int,
        sections: dict[str, str], content: str, *, is_draft: bool, prompt_id: UUID | None,
    ) -> None: ...
    async def delete_prompts(self, cutoff: datetime) -> None: ...
    async def delete_skills(self, cutoff: datetime) -> None: ...


async def purge_expired(
    repository: ExpiredResourceRepository, now: datetime, validator: AgentSectionsValidator
) -> None:
    """Stage cleanup in the caller's transaction; do not commit independently."""
    cutoff = now - RETENTION
    await repository.detach_projects(cutoff)
    await repository.delete_agents(cutoff)
    for agent in await repository.agents_with_expired_prompts(cutoff):
        template = prepare_template(agent.template, validator)
        await repository.invalidate_agent(
            agent.id, agent.version, agent.version + 1, template.sections, template.content,
            is_draft=True, prompt_id=None,
        )
    await repository.delete_prompts(cutoff)
    await repository.delete_skills(cutoff)
