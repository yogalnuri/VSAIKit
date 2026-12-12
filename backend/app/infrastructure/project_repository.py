"""SQLAlchemy project repository; transaction ownership stays with the caller."""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.projects import (
    AgentAssignment, Project as ProjectData, ProjectAssignments, ProjectConflict, ProjectWrite,
)
from app.models import AgentConfig, PromptTemplate, SkillPackage
from app.models.project import (
    Project, ProjectAgent, ProjectAgentMCP, ProjectAgentSkill, ProjectMCP, ProjectModel, ProjectPrompt, ProjectSkill,
)


class SqlAlchemyProjectRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def _read(self, project: Project) -> ProjectData:
        prompts = (await self._session.scalars(select(ProjectPrompt).where(ProjectPrompt.project_id == project.id))).all()
        models = (await self._session.scalars(select(ProjectModel).where(ProjectModel.project_id == project.id))).all()
        skills = (await self._session.scalars(select(ProjectSkill).where(ProjectSkill.project_id == project.id))).all()
        mcps = (await self._session.scalars(select(ProjectMCP).where(ProjectMCP.project_id == project.id))).all()
        agents = (await self._session.scalars(select(ProjectAgent).where(ProjectAgent.project_id == project.id))).all()
        agent_skills = (await self._session.scalars(
            select(ProjectAgentSkill).where(ProjectAgentSkill.project_id == project.id)
        )).all()
        agent_mcps = (await self._session.scalars(
            select(ProjectAgentMCP).where(ProjectAgentMCP.project_id == project.id)
        )).all()
        assignments = ProjectAssignments(
            [item.prompt_id for item in prompts],
            [item.skill_id for item in skills],
            [item.server_id for item in mcps],
            {str(item.server_id): item.tools_json for item in mcps},
            [
                AgentAssignment(
                    item.agent_id, item.prompt_id,
                    [skill.skill_id for skill in agent_skills if skill.agent_id == item.agent_id],
                    {str(mcp.server_id): mcp.tools_json for mcp in agent_mcps if mcp.agent_id == item.agent_id},
                    [mcp.server_id for mcp in agent_mcps if mcp.agent_id == item.agent_id],
                ) for item in agents
            ],
            model_ids=[item.model_id for item in models],
        )
        return ProjectData(
            project.id, project.owner_id, project.name, project.description,
            project.created_at, project.updated_at, assignments, project.execution_target,
            project.response_output_dir,
        )

    async def list_projects(self, owner_id: UUID | None) -> list[ProjectData]:
        query = select(Project).order_by(Project.name, Project.id)
        if owner_id is not None:
            query = query.where(Project.owner_id == owner_id)
        return [await self._read(project) for project in (await self._session.scalars(query)).all()]

    async def list_projects_by_ids(self, project_ids: list[UUID]) -> list[ProjectData]:
        if not project_ids:
            return []
        query = select(Project).where(Project.id.in_(project_ids)).order_by(Project.name, Project.id)
        return [await self._read(project) for project in (await self._session.scalars(query)).all()]

    async def get_project(self, project_id: UUID, *, lock: bool = False) -> ProjectData | None:
        query = select(Project).where(Project.id == project_id)
        if lock:
            query = query.with_for_update()
        project = await self._session.scalar(query.execution_options(populate_existing=True))
        return None if project is None else await self._read(project)

    async def create_project(self, owner_id: UUID, name: str, description: str) -> UUID:
        project = Project(owner_id=owner_id, name=name, description=description)
        self._session.add(project)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ProjectConflict("Resource conflicts with existing data or is still referenced") from exc
        return project.id

    async def clear_assignments(self, project_id: UUID) -> None:
        for model in (ProjectAgentMCP, ProjectAgentSkill, ProjectAgent, ProjectMCP, ProjectSkill, ProjectPrompt, ProjectModel):
            await self._session.execute(delete(model).where(model.project_id == project_id))

    async def replace_assignments(self, project_id: UUID, data: ProjectWrite) -> None:
        await self.clear_assignments(project_id)
        project = await self._session.get(Project, project_id)
        if project is None:
            raise RuntimeError("Project disappeared during update")
        project.name = data.name
        project.description = data.description
        project.execution_target = data.execution_target
        if data.response_output_dir is not None:
            project.response_output_dir = data.response_output_dir
        project.updated_at = datetime.now(timezone.utc)
        assignments = data.assignments
        self._session.add_all([
            ProjectPrompt(project_id=project_id, prompt_id=item) for item in assignments.prompt_ids
        ])
        self._session.add_all([
            ProjectSkill(project_id=project_id, skill_id=item) for item in assignments.skill_ids
        ])
        self._session.add_all([
            ProjectModel(project_id=project_id, model_id=item) for item in assignments.model_ids
        ])
        self._session.add_all([
            ProjectMCP(project_id=project_id, server_id=item, tools_json=assignments.mcp_tools[str(item)])
            for item in assignments.mcp_ids
        ])
        await self._session.flush()
        self._session.add_all([
            ProjectAgent(project_id=project_id, agent_id=item.agent_id, prompt_id=item.prompt_id)
            for item in assignments.agents
        ])
        await self._session.flush()
        for agent in assignments.agents:
            self._session.add_all([
                ProjectAgentSkill(project_id=project_id, agent_id=agent.agent_id, skill_id=item)
                for item in agent.skill_ids
            ])
            self._session.add_all([
                ProjectAgentMCP(
                    project_id=project_id, agent_id=agent.agent_id, server_id=item,
                    tools_json=agent.mcp_tools[str(item)],
                ) for item in agent.mcp_ids
            ])

    async def delete_project(self, project_id: UUID) -> None:
        await self.clear_assignments(project_id)
        project = await self._session.get(Project, project_id)
        if project is None:
            raise RuntimeError("Project disappeared during deletion")
        await self._session.delete(project)

    async def commit(self) -> None:
        try:
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ProjectConflict("Resource conflicts with existing data or is still referenced") from exc

    async def detach_expired_resources(self, cutoff: datetime) -> None:
        expired_agents = select(AgentConfig.id).where(AgentConfig.deleted_at <= cutoff)
        expired_prompts = select(PromptTemplate.id).where(PromptTemplate.deleted_at <= cutoff)
        expired_skills = select(SkillPackage.id).where(SkillPackage.deleted_at <= cutoff)
        await self._session.execute(delete(ProjectAgent).where(ProjectAgent.agent_id.in_(expired_agents)))
        await self._session.execute(
            update(ProjectAgent).where(ProjectAgent.prompt_id.in_(expired_prompts)).values(prompt_id=None)
        )
        await self._session.execute(delete(ProjectPrompt).where(ProjectPrompt.prompt_id.in_(expired_prompts)))
        await self._session.execute(delete(ProjectAgentSkill).where(ProjectAgentSkill.skill_id.in_(expired_skills)))
        await self._session.execute(delete(ProjectSkill).where(ProjectSkill.skill_id.in_(expired_skills)))
