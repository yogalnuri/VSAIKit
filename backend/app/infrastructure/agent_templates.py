"""Adapter between ORM agents, HTTP schema validation and template use cases."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.application.agent_templates import AgentTemplate, prepare_template
from app.models import AgentConfig
from app.schemas.configuration import AgentSections


class PydanticAgentSectionsValidator:
    def validate(self, sections: dict[str, str]) -> dict[str, str]:
        return AgentSections.model_validate(sections).model_dump()


async def synchronize_template(session: AsyncSession, agent: AgentConfig) -> None:
    result = prepare_template(
        AgentTemplate(
            agent.name, agent.role, agent.description, "",
            agent.tools or [], agent.agent_sections or {}, agent.template_content,
        ),
        PydanticAgentSectionsValidator(),
    )
    agent.agent_sections = result.sections
    agent.template_content = result.content
