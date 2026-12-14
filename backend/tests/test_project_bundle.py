from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.application.projects import AgentAssignment, EffectiveAgent, Project, ProjectAssignments
from app.domain.authorization import ResourceType, UserRole
from app.identity import projects
from app.models import AgentConfig, KnowledgeChunk, LLMModelConfig, MCPServerConfig, PromptTemplate, SkillPackage


@pytest.mark.asyncio
async def test_project_bundle_includes_complete_authorized_snapshot_without_mcp_credentials(monkeypatch):
    project_id, owner, agent_id, prompt_id, skill_id, mcp_id, model_id = (uuid4() for _ in range(7))
    now = datetime.now(timezone.utc)
    assignment = AgentAssignment(agent_id, prompt_id, [skill_id], {str(mcp_id): ["read"]}, [mcp_id],
                                 llm_model_id=model_id)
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
        project_id, agent_id, prompt_id, [skill_id], {str(mcp_id): ["read"]}, model_id,
    )
    monkeypatch.setattr(projects, "project_assignment_service", lambda *_: assignments)
    authorize = AsyncMock(return_value=True)
    monkeypatch.setattr(projects, "authorize_resource", authorize)
    values = {
        (AgentConfig, agent_id): SimpleNamespace(
            id=agent_id, name="Agente", role="subagente_tipo_1", description=None, version=2,
            tools=[], requires_approval=True, routing_instructions="ruta", agent_sections={"objective": "objetivo"},
            template_content="Instrucciones del agente",
            response_template="# Resumen", response_template_name="respuesta.md",
        ),
        (PromptTemplate, prompt_id): SimpleNamespace(
            id=prompt_id, slug="prompt", name="Prompt", description=None, version=1,
            system_prompt="sistema", user_prompt_template="{ticket}", output_schema_json=None, tools=[],
        ),
        (SkillPackage, skill_id): SimpleNamespace(
            id=skill_id, name="skill", title="Skill", description=None, format="agent_skill",
            entrypoint="SKILL.md", files={"SKILL.md": "# Skill"}, tools=[], mcp_tools_json={},
        ),
        (MCPServerConfig, mcp_id): SimpleNamespace(
            id=mcp_id, name="MCP", description="", transport_type="stdio", enabled_tools_json=["read"],
            command_or_url="sensitive-command", args_json=["sensitive-argument"], env_vars_json={"TOKEN": "secret"},
        ),
        (LLMModelConfig, model_id): SimpleNamespace(
            id=model_id, name="Modelo", provider="ollama", model_identifier="model",
            temperature=0.2, max_tokens=1024, is_available=True,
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
    session.scalar.return_value = SimpleNamespace(kind="ollama", display_name="Ollama", base_url=None)
    workflow_rows, chunk_rows = MagicMock(), MagicMock()
    workflow_rows.all.return_value = [workflow]
    chunk_rows.all.return_value = [chunk]
    session.scalars.side_effect = [workflow_rows, chunk_rows]
    actor = SimpleNamespace(id=owner, role=UserRole.ADMINISTRATOR)

    bundle = await projects.get_project_bundle(project_id, session, AsyncMock(), actor)

    assert bundle.bundle_version == 2
    assert [model.id for model in bundle.models] == [model_id]
    assert bundle.models[0].is_available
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
    assert any(call.args[2:] == (ResourceType.MODEL, model_id) for call in authorize.await_args_list)


@pytest.mark.asyncio
async def test_project_bundle_does_not_export_when_model_access_denied(monkeypatch):
    project_id, owner, agent_id, prompt_id, model_id = (uuid4() for _ in range(5))
    now = datetime.now(timezone.utc)
    assignment = AgentAssignment(agent_id, prompt_id, [], {}, [], llm_model_id=model_id)
    data = Project(project_id, owner, "Proyecto", "", now, now,
                   ProjectAssignments([], [], [], {}, [assignment], provider_kinds=["ollama"]))
    repository = AsyncMock()
    repository.get_project.return_value = data
    assignments = AsyncMock()
    assignments.effective_agent.return_value = EffectiveAgent(project_id, agent_id, prompt_id, [], {}, model_id)
    monkeypatch.setattr(projects, "SqlAlchemyProjectRepository", lambda _: repository)
    monkeypatch.setattr(projects, "project_assignment_service", lambda *_: assignments)
    monkeypatch.setattr(projects, "authorize_resource", AsyncMock(return_value=False))
    session = AsyncMock()
    session.get.return_value = SimpleNamespace(
        id=agent_id, name="Agente", role="router", description=None, version=1, tools=[],
        requires_approval=False, routing_instructions="", agent_sections={}, template_content="",
        response_template="", response_template_name="",
    )
    with pytest.raises(HTTPException) as exc:
        await projects.get_project_bundle(project_id, session, AsyncMock(), SimpleNamespace(id=owner, role=UserRole.ADMINISTRATOR))
    assert exc.value.status_code == 404
    session.scalars.assert_not_awaited()
