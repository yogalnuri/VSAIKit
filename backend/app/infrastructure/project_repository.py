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
    Project, ProjectAgent, ProjectAgentMCP, ProjectAgentParent, ProjectAgentSkill, ProjectLLMProvider,
    ProjectMCP, ProjectPrompt, ProjectSkill,
)
from app.infrastructure.publications import PublicationStore


class SqlAlchemyProjectRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def _read(self, project: Project) -> ProjectData:
        prompts = (await self._session.scalars(select(ProjectPrompt).where(ProjectPrompt.project_id == project.id))).all()
        skills = (await self._session.scalars(select(ProjectSkill).where(ProjectSkill.project_id == project.id))).all()
        mcps = (await self._session.scalars(select(ProjectMCP).where(ProjectMCP.project_id == project.id))).all()
        agents = (await self._session.scalars(select(ProjectAgent).where(ProjectAgent.project_id == project.id))).all()
        providers = (await self._session.scalars(
            select(ProjectLLMProvider).where(ProjectLLMProvider.project_id == project.id)
        )).all()
        agent_skills = (await self._session.scalars(
            select(ProjectAgentSkill).where(ProjectAgentSkill.project_id == project.id)
        )).all()
        agent_mcps = (await self._session.scalars(
            select(ProjectAgentMCP).where(ProjectAgentMCP.project_id == project.id)
        )).all()
        agent_parents = (await self._session.scalars(
            select(ProjectAgentParent).where(ProjectAgentParent.project_id == project.id)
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
                    [parent.parent_agent_id for parent in agent_parents if parent.agent_id == item.agent_id],
                    item.temperature, item.max_tokens,
                ) for item in agents
            ],
            provider_kinds=[item.provider_kind for item in providers],
            system_prompt_id=project.system_prompt_id,
        )
        return ProjectData(
            project.id, project.owner_id, project.name, project.description,
            project.created_at, project.updated_at, assignments, project.execution_target,
            project.response_output_dir,
            project.is_draft,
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

    async def publication_snapshot(self, project_id: UUID) -> dict:
        from app.services.projects import project_read_schema
        from app.models.project import ProjectWorkflow
        project = await self.get_project(project_id)
        snapshot = project_read_schema(project).model_dump(mode="json")
        workflows = (await self._session.scalars(select(ProjectWorkflow).where(
            ProjectWorkflow.project_id == project_id).order_by(ProjectWorkflow.created_at))).all()
        snapshot["workflows"] = [
            {**item.definition_json, "id": str(item.id), "project_id": str(project_id), "version": item.version}
            for item in workflows
        ]
        return snapshot

    async def create_project(self, owner_id: UUID, name: str, description: str) -> UUID:
        project = Project(owner_id=owner_id, name=name, description=description)
        self._session.add(project)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ProjectConflict("Resource conflicts with existing data or is still referenced") from exc
        if not hasattr(self, "_created"):
            self._created = set()
        self._created.add(project.id)
        return project.id

    async def clear_assignments(self, project_id: UUID) -> None:
        for model in (
            ProjectAgentParent, ProjectAgentMCP, ProjectAgentSkill, ProjectAgent,
            ProjectMCP, ProjectSkill, ProjectPrompt, ProjectLLMProvider,
        ):
            await self._session.execute(delete(model).where(model.project_id == project_id))

    async def replace_assignments(self, project_id: UUID, data: ProjectWrite) -> None:
        from app.schemas.project import ProjectWrite as ProjectWriteSchema
        from app.services.projects import project_read_schema
        from app.models.project import ProjectWorkflow

        project = await self._session.get(Project, project_id)
        if project is None:
            raise RuntimeError("Project disappeared during update")
        store = PublicationStore(self._session)
        current = project_read_schema(await self._read(project)).model_dump(mode="json")
        workflows = (await self._session.scalars(select(ProjectWorkflow).where(
            ProjectWorkflow.project_id == project_id))).all()
        current["workflows"] = [
            {**item.definition_json, "id": str(item.id), "project_id": str(project_id), "version": item.version}
            for item in workflows
        ]
        state = await store.find("projects", project_id, lock=True)
        if state is None and project_id not in getattr(self, "_created", set()):
            await store.baseline("projects", project, current)
        assignments = data.assignments
        payload = ProjectWriteSchema(
            name=data.name, description=data.description, execution_target=data.execution_target,
            response_output_dir=data.response_output_dir if data.response_output_dir is not None else project.response_output_dir,
            is_draft=data.is_draft, prompt_ids=assignments.prompt_ids, skill_ids=assignments.skill_ids,
            system_prompt_id=assignments.system_prompt_id,
            provider_kinds=assignments.provider_kinds, allowed_mcp_ids=assignments.mcp_ids, mcp_tools_json=assignments.mcp_tools,
            agents=[{
                "agent_id": item.agent_id, "prompt_id": item.prompt_id, "skill_ids": item.skill_ids,
                "allowed_mcp_ids": item.mcp_ids, "mcp_tools_json": item.mcp_tools,
                "parent_agent_ids": item.parent_ids,
                "temperature": item.temperature, "max_tokens": item.max_tokens,
            } for item in assignments.agents],
        ).model_dump(mode="json")
        payload["workflows"] = (state.draft_snapshot if state and state.draft_snapshot else current).get("workflows", [])
        if project_id in getattr(self, "_created", set()):
            project.is_draft = data.is_draft
            if data.is_draft:
                await store.baseline("projects", project, {**current, **payload})
                return
        elif data.is_draft:
            await store.save("projects", project, payload, draft=True, expected=data.expected_draft_revision,
                             expected_published=data.expected_published_version)
            return
        else:
            from app.schemas.project_workflow import ProjectWorkflowDefinition
            assigned = {item.agent_id for item in data.assignments.agents}
            for workflow in payload["workflows"]:
                definition = ProjectWorkflowDefinition.model_validate({
                    key: value for key, value in workflow.items() if key in ProjectWorkflowDefinition.model_fields
                })
                if not definition.agent_ids().issubset(assigned):
                    from app.domain.projects import ProjectAssignmentError
                    raise ProjectAssignmentError("Workflow agents must be assigned to project")
            await store.save("projects", project, payload, draft=False, expected=data.expected_draft_revision,
                             expected_published=data.expected_published_version)
        await self._replace_active(project_id, data)
        if project_id not in getattr(self, "_created", set()):
            existing = {item.id: item for item in workflows}
            keep = set()
            for item in payload["workflows"]:
                item_id = UUID(item["id"])
                keep.add(item_id)
                workflow = existing.get(item_id)
                if workflow is None:
                    workflow = ProjectWorkflow(id=item_id, project_id=project_id)
                    self._session.add(workflow)
                workflow.definition_json = {
                    key: value for key, value in item.items() if key not in ("id", "project_id", "version")
                }
                workflow.version = item["version"]
            for item_id, workflow in existing.items():
                if item_id not in keep:
                    await self._session.delete(workflow)
        if project_id in getattr(self, "_created", set()):
            await self._session.flush()
            await store.baseline("projects", project, {**current, **payload})

    async def _replace_active(self, project_id: UUID, data: ProjectWrite) -> None:
        project = await self._session.get(Project, project_id)
        if project is None:
            raise RuntimeError("Project disappeared during update")
        project.name = data.name
        project.description = data.description
        project.system_prompt_id = data.assignments.system_prompt_id
        project.execution_target = data.execution_target
        if data.response_output_dir is not None:
            project.response_output_dir = data.response_output_dir
        project.updated_at = datetime.now(timezone.utc)
        assignments = data.assignments
        specs = [
            (ProjectPrompt, ("prompt_id",), [{"prompt_id": item} for item in assignments.prompt_ids]),
            (ProjectSkill, ("skill_id",), [{"skill_id": item} for item in assignments.skill_ids]),
            (ProjectLLMProvider, ("provider_kind",), [{"provider_kind": item} for item in assignments.provider_kinds]),
            (ProjectMCP, ("server_id",), [
                {"server_id": item, "tools_json": assignments.mcp_tools[str(item)]} for item in assignments.mcp_ids
            ]),
            (ProjectAgent, ("agent_id",), [
                {"agent_id": item.agent_id, "prompt_id": item.prompt_id,
                 "temperature": item.temperature, "max_tokens": item.max_tokens}
                for item in assignments.agents
            ]),
            (ProjectAgentSkill, ("agent_id", "skill_id"), [
                {"agent_id": agent.agent_id, "skill_id": item}
                for agent in assignments.agents for item in agent.skill_ids
            ]),
            (ProjectAgentMCP, ("agent_id", "server_id"), [
                {"agent_id": agent.agent_id, "server_id": item, "tools_json": agent.mcp_tools[str(item)]}
                for agent in assignments.agents for item in agent.mcp_ids
            ]),
            (ProjectAgentParent, ("agent_id", "parent_agent_id"), [
                {"agent_id": agent.agent_id, "parent_agent_id": item}
                for agent in assignments.agents for item in agent.parent_ids
            ]),
        ]
        existing, desired = {}, {}
        for model, keys, values in specs:
            existing[model] = {tuple(getattr(row, key) for key in keys): row for row in
                               (await self._session.scalars(select(model).where(
                                   model.project_id == project_id))).all()}
            desired[model] = {tuple(value[key] for key in keys): value for value in values}
        # Conserva IDs de relaciones sin cambios y respeta las FK compuestas en cada flush.
        for model in (ProjectAgentParent, ProjectAgentMCP, ProjectAgentSkill, ProjectAgent):
            for key, row in existing[model].items():
                if key not in desired[model]:
                    await self._session.delete(row)
            await self._session.flush()
        for group in (specs[:4], specs[4:]):
            for model, _, _ in group:
                for key, values in desired[model].items():
                    row = existing[model].get(key)
                    if row is None:
                        row = model(project_id=project_id, **values)
                        self._session.add(row)
                    else:
                        for field, value in values.items():
                            setattr(row, field, value)
            await self._session.flush()
        for model in (ProjectPrompt, ProjectSkill, ProjectLLMProvider, ProjectMCP):
            for key, row in existing[model].items():
                if key not in desired[model]:
                    await self._session.delete(row)
        await self._session.flush()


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
