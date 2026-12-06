"""SQL and Pydantic adapters for prompt versions and templates."""

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.prompt_templates import PromptTemplateData, synchronize
from app.application.prompts import next_prompt_version as select_next_version
from app.models import PromptTemplate, PromptVersion
from app.schemas.configuration import PromptCreate, PromptSections


class PydanticPromptSectionsValidator:
    def validate(self, sections: dict[str, str]) -> dict[str, str]:
        return PromptSections.model_validate(sections).model_dump()


async def next_prompt_version(session: AsyncSession, slug: str, current: int = 0) -> int:
    await session.execute(
        text("SELECT pg_advisory_xact_lock(7821, hashtext(:slug))"), {"slug": slug},
    )
    stored = await session.scalar(select(func.max(PromptTemplate.version)).where(PromptTemplate.slug == slug))
    history = await session.scalar(select(func.max(PromptVersion.version)).where(PromptVersion.slug == slug))
    return select_next_version(stored, history, current)


async def synchronize_prompt(
    session: AsyncSession, prompt: PromptTemplate, *, legacy: bool = False,
    infer_variables: bool = False, documentation: str | None = None,
) -> None:
    result = synchronize(
        PromptTemplateData(
            prompt.slug, prompt.version, prompt.name, prompt.description, prompt.tools or [],
            prompt.variables or [], prompt.prompt_sections or {}, prompt.system_prompt,
            prompt.user_prompt_template, prompt.template_content or "",
        ),
        PydanticPromptSectionsValidator(), legacy=legacy, infer_variables=infer_variables,
        documentation=documentation,
    )
    prompt.prompt_sections = result.sections
    prompt.name = result.name
    prompt.tools = result.tools
    prompt.system_prompt = result.system_prompt
    prompt.user_prompt_template = result.user_prompt_template
    prompt.variables = result.variables
    prompt.template_content = result.content
    PromptCreate.model_validate(prompt)


def snapshot_prompt(
    session: AsyncSession, prompt: PromptTemplate, source_version: int | None = None,
) -> None:
    session.add(PromptVersion(
        prompt_id=prompt.id, slug=prompt.slug, version=prompt.version, source_version=source_version,
        snapshot=PromptCreate.model_validate(prompt).model_dump(mode="json"),
    ))
