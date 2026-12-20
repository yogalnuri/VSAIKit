"""Compatibility and HTTP-schema mapping for project operations."""

from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.application.projects import (
    AgentAssignment, Authorize, EffectiveAgent, Project as ProjectData, ProjectAssignments,
    ProjectWrite as ProjectWriteData,
)
from app.composition import project_assignment_service
from app.domain.authorization import ResourceType
from app.infrastructure.project_repository import SqlAlchemyProjectRepository
from app.models import AgentConfig, PromptTemplate, SkillPackage
from app.models.project import Project
from app.schemas.project import ProjectAgentAssignment, ProjectAgentEffective, ProjectRead, ProjectWrite


def assignment_data(value: ProjectAgentAssignment) -> AgentAssignment:
    return AgentAssignment(
        value.agent_id, value.prompt_id, list(value.skill_ids), dict(value.mcp_tools_json),
        list(value.allowed_mcp_ids), list(value.parent_agent_ids),
    )


def project_write_data(value: ProjectWrite) -> ProjectWriteData:
    return ProjectWriteData(
        value.name, value.description,
        ProjectAssignments(
            list(value.prompt_ids), list(value.skill_ids), list(value.allowed_mcp_ids),
            dict(value.mcp_tools_json), [assignment_data(item) for item in value.agents],
            provider_kinds=list(value.provider_kinds),
            system_prompt_id=value.system_prompt_id,
        ),
        value.execution_target,
        value.response_output_dir,
        value.is_draft,
        value.expected_draft_revision,
        value.expected_published_version,
    )


def project_read_schema(data: ProjectData) -> ProjectRead:
    assignments = data.assignments
    return ProjectRead(
        id=data.id, owner_id=data.owner_id, name=data.name, description=data.description,
        execution_target=data.execution_target,
        response_output_dir=data.response_output_dir,
        system_prompt_id=assignments.system_prompt_id,
        is_draft=data.is_draft,
        created_at=data.created_at, updated_at=data.updated_at,
        prompt_ids=assignments.prompt_ids, skill_ids=assignments.skill_ids,
        provider_kinds=assignments.provider_kinds,
        allowed_mcp_ids=assignments.mcp_ids, mcp_tools_json=assignments.mcp_tools,
        agents=[
            ProjectAgentAssignment(
                agent_id=item.agent_id, prompt_id=item.prompt_id, skill_ids=item.skill_ids,
                allowed_mcp_ids=item.mcp_ids, mcp_tools_json=item.mcp_tools,
                parent_agent_ids=item.parent_ids,
            ) for item in assignments.agents
        ],
    )



def effective_schema(data: EffectiveAgent) -> ProjectAgentEffective:
    return ProjectAgentEffective(
        project_id=data.project_id, agent_id=data.agent_id, prompt_id=data.prompt_id,
        skill_ids=data.skill_ids, allowed_mcp_ids=[UUID(item) for item in data.mcp_tools],
        mcp_tools_json=data.mcp_tools,
    )


async def read_project(session: AsyncSession, project: Project) -> ProjectRead:
    data = await SqlAlchemyProjectRepository(session).get_project(project.id)
    if data is None:
        raise RuntimeError("Project disappeared during lookup")
    return project_read_schema(data)


async def clear_project_assignments(session: AsyncSession, project_id: UUID) -> None:
    await SqlAlchemyProjectRepository(session).clear_assignments(project_id)


async def save_project_assignments(session: AsyncSession, project: Project, payload: ProjectWrite) -> None:
    await SqlAlchemyProjectRepository(session).replace_assignments(project.id, project_write_data(payload))


async def require_published(
    session: AsyncSession, kind: ResourceType, item_id: UUID, authorize: Authorize,
) -> AgentConfig | PromptTemplate | SkillPackage:
    await project_assignment_service(session, authorize).require_published(kind, item_id)
    model = {
        ResourceType.AGENT: AgentConfig, ResourceType.PROMPT: PromptTemplate,
        ResourceType.SKILL: SkillPackage,
    }[kind]
    item = await session.get(model, item_id, populate_existing=True)
    if item is None:
        raise RuntimeError("Published resource disappeared during lookup")
    return item


async def effective_agent(
    session: AsyncSession, project_id: UUID, assignment: ProjectAgentAssignment,
    project_tools: dict[str, list[str]], authorize: Authorize,
) -> ProjectAgentEffective:
    result = await project_assignment_service(session, authorize).effective_agent(
        project_id, assignment_data(assignment), project_tools
    )
    return effective_schema(result)


async def validate_project(
    session: AsyncSession, project_id: UUID, payload: ProjectWrite, authorize: Authorize,
) -> None:
    await project_assignment_service(session, authorize).validate(project_id, project_write_data(payload).assignments)


async def detach_expired_project_resources(session: AsyncSession, cutoff: datetime) -> None:
    await SqlAlchemyProjectRepository(session).detach_expired_resources(cutoff)
