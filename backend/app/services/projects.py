"""Compatibility and HTTP-schema mapping for project operations."""

from datetime import datetime
from hashlib import sha256
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy.ext.asyncio import AsyncSession

from app.application.projects import (
    AgentAssignment, Authorize, EffectiveAgent, Project as ProjectData, ProjectAssignments,
    ProjectWrite as ProjectWriteData,
)
from app.composition import project_assignment_service
from app.domain.authorization import ResourceType
from app.infrastructure.project_queries import (
    mcp_servers_by_ids, providers_by_kinds, skills_by_ids,
)
from app.infrastructure.project_repository import SqlAlchemyProjectRepository
from app.models import AgentConfig, PromptTemplate, SkillPackage
from app.models.project import Project
from app.schemas.project import (
    ProjectAgentAssignment,
    ProjectAgentEffective,
    ProjectInstallation,
    ProjectInstallRequirement,
    ProjectRead,
    ProjectWrite,
)


def build_installation(project_name: str, requirements: list[ProjectInstallRequirement]) -> ProjectInstallation:
    """Build the installation prompt; the version hash changes whenever the requirements change."""
    lines = [f"Instala los requisitos del proyecto {project_name} antes de usar sus agentes.", "Pide aprobación para cada paso y no omitas ninguno."]
    for item in requirements:
        lines.append(f"- [{item.kind}] {item.name}: {item.action}")
        if item.command:
            lines.append(f"  Comando: {item.command}")
    prompt = "\n".join(lines)
    digest = sha256("|".join(f"{item.kind}:{item.id}:{item.name}:{item.command}" for item in requirements).encode()).hexdigest()[:16]
    return ProjectInstallation(version=digest, prompt=prompt, requirements=requirements)


def provider_action(provider) -> str:
    """Pasos de conexión que el usuario debe completar para el proveedor asignado al proyecto."""
    name = provider.display_name
    if provider.kind == "ollama":
        return f"Arrancar Ollama en local y tener disponible el modelo del proyecto ({name}, {provider.base_url or 'http://localhost:11434'})."
    if provider.is_local:
        return f"Arrancar {name} en local en {provider.base_url or 'la URL configurada'} y cargar el modelo del proyecto."
    if provider.auth_type == "vscode_account":
        return f"Iniciar sesión en {name} desde la cuenta de VS Code."
    if provider.auth_type == "aws_bedrock_key":
        return f"Configurar las credenciales de AWS para {name} en el equipo."
    return f"Configurar la API key de {name} con el comando «Argos: Configurar API key del proveedor de IA»."


def installation_requirements(providers, mcp_servers, skills) -> list[ProjectInstallRequirement]:
    """Requisitos de instalación a partir de proveedores, MCPs y skills (objetos con id, name, kind o command)."""
    return [
        ProjectInstallRequirement(kind="provider", id=uuid5(NAMESPACE_URL, provider.kind), name=provider.display_name, action=provider_action(provider))
        for provider in providers
    ] + [
        ProjectInstallRequirement(kind="mcp_server", id=server.id, name=server.name, action=f"Configurar y arrancar el MCP {server.name} en local.", command=server.install_command)
        for server in mcp_servers
    ] + [
        ProjectInstallRequirement(kind="skill", id=skill.id, name=skill.name, action=f"Instalar la skill {skill.name} en el workspace.", command=skill.install_command)
        for skill in skills
    ]


def project_installation(project_name: str, providers, mcp_servers, skills) -> ProjectInstallation:
    return build_installation(project_name, installation_requirements(providers, mcp_servers, skills))


async def draft_installation(session: AsyncSession, snapshot: dict, authorize=None) -> ProjectInstallation:
    """Vista previa de instalación del borrador: asignaciones directas y de agentes, sin fusionar agentes estándar.
    Si se pasa `authorize`, se comprueba el acceso a cada MCP y skill antes de mostrar sus nombres."""
    agents = snapshot.get("agents", [])
    skill_ids = {*snapshot.get("skill_ids", []), *(skill for item in agents for skill in item.get("skill_ids", []))}
    mcp_ids = {
        *snapshot.get("allowed_mcp_ids", []), *snapshot.get("mcp_tools_json", {}),
        *(mcp for item in agents for mcp in [*item.get("allowed_mcp_ids", []), *item.get("mcp_tools_json", {})]),
    }
    if authorize is not None:
        for skill_id in skill_ids:
            await authorize(ResourceType.SKILL, UUID(str(skill_id)))
        for mcp_id in mcp_ids:
            await authorize(ResourceType.MCP, UUID(str(mcp_id)))
    providers = await providers_by_kinds(session, list(snapshot.get("provider_kinds", [])))
    servers = await mcp_servers_by_ids(session, [UUID(str(item)) for item in mcp_ids])
    skills = await skills_by_ids(session, [UUID(str(item)) for item in skill_ids])
    return project_installation(snapshot.get("name", ""), providers, servers, skills)


def assignment_data(value: ProjectAgentAssignment) -> AgentAssignment:
    return AgentAssignment(
        value.agent_id, value.prompt_id, list(value.skill_ids), dict(value.mcp_tools_json),
        list(value.allowed_mcp_ids), list(value.parent_agent_ids),
        value.temperature, value.max_tokens,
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
                temperature=item.temperature, max_tokens=item.max_tokens,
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
