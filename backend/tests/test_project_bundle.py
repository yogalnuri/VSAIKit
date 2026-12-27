from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.application.projects import AgentAssignment, EffectiveAgent, Project, ProjectAssignments
from app.domain.authorization import ResourceType, UserRole
from app.identity import projects
from app.models import AgentConfig, KnowledgeChunk, MCPServerConfig, PromptTemplate, SkillPackage


from app.schemas.configuration import check_install_command
from app.services.projects import build_installation, draft_installation
from app.schemas.project import ProjectInstallRequirement


def test_installation_version_changes_with_requirements():
    provider = ProjectInstallRequirement(kind="provider", id=uuid4(), name="OpenAI", action="Verificar acceso.")
    base = build_installation("Demo", [provider])
    same = build_installation("Demo", [provider])
    extended = build_installation("Demo", [provider, ProjectInstallRequirement(
        kind="skill", id=uuid4(), name="Skill", action="Instalar la skill Skill en el workspace.")])

    assert base.version == same.version
    assert base.version != extended.version
    assert "[provider] OpenAI" in base.prompt


@pytest.mark.parametrize("command", [
    "npx server --token=abc", "pip install x --password hunter2", "curl -H 'Authorization: Bearer abc'",
    "git clone https://user:pass@example.com/repo", "tool --api-key sk-1",
])
def test_install_command_rejects_credentials(command):
    with pytest.raises(ValueError, match="credenciales"):
        check_install_command(command)


def test_install_command_accepts_plain_command_and_empty_value():
    assert check_install_command("npm install -g tool@1.2") == "npm install -g tool@1.2"
    assert check_install_command("") == ""


@pytest.mark.asyncio
async def test_draft_installation_lists_commands_and_checks_access_before_reading():
    mcp_id, skill_id = uuid4(), uuid4()
    servers = [SimpleNamespace(id=mcp_id, name="Docs", install_command="npx docs-mcp")]
    skills = [SimpleNamespace(id=skill_id, name="Review", install_command="")]
    session = MagicMock()
    session.scalars = AsyncMock(side_effect=[
        SimpleNamespace(all=lambda: servers), SimpleNamespace(all=lambda: skills),
    ])
    snapshot = {"name": "Demo", "allowed_mcp_ids": [str(mcp_id)], "skill_ids": [str(skill_id)]}
    authorized = []

    async def authorize(resource_type, resource_id):
        authorized.append((resource_type, resource_id))

    preview = await draft_installation(session, snapshot, authorize)

    assert {(item.kind, item.command) for item in preview.requirements} == {
        ("mcp_server", "npx docs-mcp"), ("skill", ""),
    }
    assert set(authorized) == {(ResourceType.MCP, mcp_id), (ResourceType.SKILL, skill_id)}

    async def deny(resource_type, resource_id):
        raise HTTPException(status_code=403, detail="denied")

    session.scalars.reset_mock()
    with pytest.raises(HTTPException):
        await draft_installation(session, snapshot, deny)
    session.scalars.assert_not_called()


@pytest.mark.asyncio
async def test_project_bundle_includes_complete_authorized_snapshot_without_mcp_credentials(monkeypatch):
    project_id, owner, agent_id, prompt_id, skill_id, mcp_id = (uuid4() for _ in range(6))
    now = datetime.now(timezone.utc)
    assignment = AgentAssignment(agent_id, prompt_id, [skill_id], {str(mcp_id): ["read"]}, [mcp_id])
    data = Project(
        project_id, owner, "Proyecto", "", now, now,
        ProjectAssignments([prompt_id], [skill_id], [mcp_id], {str(mcp_id): ["read"]},
                           [assignment], provider_kinds=["ollama"]),
    )
    repository = AsyncMock()
    repository.get_project.return_value = data
    monkeypatch.setattr(projects, "SqlAlchemyProjectRepository", lambda _: repository)
    assignments = AsyncMock()
    assignments.effective_agent.return_value = EffectiveAgent(
        project_id, agent_id, prompt_id, [skill_id], {str(mcp_id): ["read"]},
    )
    monkeypatch.setattr(projects, "project_assignment_service", lambda *_: assignments)
    authorize = AsyncMock(return_value=True)
    monkeypatch.setattr(projects, "authorize_resource", authorize)
    monkeypatch.setattr(projects, "agent_parent_links", AsyncMock(return_value={}))
    values = {
        (AgentConfig, agent_id): SimpleNamespace(
            id=agent_id, name="Agente", role="subagente_tipo_1", description=None, version=2,
            tools=[], requires_approval=True, routing_instructions="ruta", agent_sections={"objective": "objetivo"},
            template_content="Instrucciones del agente",
            response_template="# Resumen", response_template_name="respuesta.md",
        ),
        (PromptTemplate, prompt_id): SimpleNamespace(
            id=prompt_id, slug="prompt", name="Prompt", description=None, version=1, prompt_type="user",
            system_prompt="", user_prompt_template="{ticket}", output_schema_json=None, tools=[],
        ),
        (SkillPackage, skill_id): SimpleNamespace(
            id=skill_id, name="skill", title="Skill", description=None, format="agent_skill",
            entrypoint="SKILL.md", files={"SKILL.md": "# Skill"}, tools=[], mcp_tools_json={},
            install_command="npx skill-installer add skill",
        ),
        (MCPServerConfig, mcp_id): SimpleNamespace(
            id=mcp_id, name="MCP", description="", transport_type="stdio", enabled_tools_json=["read"],
            command_or_url="sensitive-command", args_json=["sensitive-argument"], env_vars_json={"TOKEN": "secret"},
            install_command="npx mcp-install",
        ),
    }
    step_id = uuid4()
    workflow = SimpleNamespace(
        id=uuid4(), project_id=project_id, version=1, definition_json={
            "name": "Flujo", "router_agent_id": str(agent_id), "initial_step_id": str(step_id),
            "steps": [{"id": str(step_id), "name": "Inicio", "agent_ids": [str(agent_id)]}],
        },
    )
    chunk = SimpleNamespace(
        id=uuid4(), agent_id=agent_id, source_name="manual.md", content="Contenido",
        metadata_json={"chunk_index": 0, "private_metadata": "not exported"},
    )
    session = AsyncMock()
    session.get.side_effect = lambda kind, item_id: values.get((kind, item_id))
    session.scalar.return_value = SimpleNamespace(kind="ollama", display_name="Ollama", base_url=None, auth_type="none", is_local=True)
    workflow_rows, chunk_rows = MagicMock(), MagicMock()
    workflow_rows.all.return_value = [workflow]
    chunk_rows.all.return_value = [chunk]
    session.scalars.side_effect = [workflow_rows, chunk_rows]
    actor = SimpleNamespace(id=owner, role=UserRole.ADMINISTRATOR)

    bundle = await projects.get_project_bundle(project_id, session, AsyncMock(), actor)

    assert bundle.bundle_version == 2
    assert bundle.providers[0].kind == "ollama"
    assert bundle.agents[0].agent_sections["objective"] == "objetivo"
    assert bundle.agents[0].template_content == "Instrucciones del agente"
    assert bundle.prompts[0].user_prompt_template == "{ticket}"
    assert bundle.workflows[0].id == workflow.id
    assert bundle.knowledge[0].content == "Contenido"
    payload = bundle.model_dump_json()
    assert "sensitive-command" not in payload and "secret" not in payload and "private_metadata" not in payload
    sql = str(session.scalars.await_args_list[1].args[0])
    assert "knowledge_chunks.project_id" in sql and "knowledge_chunks.agent_id" in sql

