"""Use case for rendering prompt template content and variables."""

from dataclasses import dataclass
from typing import Protocol

from app.domain.prompt_template import (
    adapt_prompt_sections, render_prompt_document, render_prompt_instructions, template_variables,
)


@dataclass(frozen=True)
class PromptTemplateData:
    slug: str
    version: int
    name: str
    description: str | None
    tools: list[str]
    variables: list[str]
    sections: dict[str, str]
    system_prompt: str
    user_prompt_template: str
    content: str


@dataclass(frozen=True)
class RenderedPrompt:
    name: str
    tools: list[str]
    variables: list[str]
    sections: dict[str, str]
    system_prompt: str
    user_prompt_template: str
    content: str


class PromptSectionsValidator(Protocol):
    def validate(self, sections: dict[str, str]) -> dict[str, str]: ...


def synchronize(
    prompt: PromptTemplateData, validator: PromptSectionsValidator, *,
    legacy: bool = False, infer_variables: bool = False, documentation: str | None = None,
) -> RenderedPrompt:
    sections = prompt.sections
    if legacy or not sections:
        previous = sections.get("legacy_documentation", prompt.content or "")
        sections = adapt_prompt_sections(
            prompt.system_prompt, prompt.user_prompt_template,
            previous if documentation is None else documentation,
        )
    sections = validator.validate(sections)
    name = prompt.name or prompt.slug
    tools = prompt.tools or []
    system, user = render_prompt_instructions(sections)
    variables = template_variables(user) if infer_variables else prompt.variables or []
    content = render_prompt_document(
        prompt.slug, prompt.version, name, prompt.description, tools, variables, sections,
    )
    return RenderedPrompt(name, tools, variables, sections, system, user, content)
