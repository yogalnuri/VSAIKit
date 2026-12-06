"""Use case for normalizing and rendering configured agent templates."""

from dataclasses import dataclass
from typing import Protocol

from app.domain.agent_template import adapt_legacy_template, render_agent_template


@dataclass(frozen=True)
class AgentTemplate:
    name: str
    role: str
    description: str | None
    model_identifier: str
    tools: list[str]
    sections: dict[str, str]
    content: str


@dataclass(frozen=True)
class RenderedAgentTemplate:
    sections: dict[str, str]
    content: str


class AgentSectionsValidator(Protocol):
    def validate(self, sections: dict[str, str]) -> dict[str, str]: ...


def normalized_sections(template: AgentTemplate, validator: AgentSectionsValidator) -> dict[str, str]:
    sections = template.sections or adapt_legacy_template(template.content, template.role, template.description)
    return validator.validate(sections)


def synchronize(template: AgentTemplate, sections: dict[str, str]) -> RenderedAgentTemplate:
    return RenderedAgentTemplate(
        sections,
        render_agent_template(template.name, template.description, template.model_identifier, template.tools, sections),
    )


def prepare_template(template: AgentTemplate, validator: AgentSectionsValidator) -> RenderedAgentTemplate:
    return synchronize(template, normalized_sections(template, validator))
