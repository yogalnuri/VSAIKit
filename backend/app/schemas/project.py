from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from app.schemas.project_workflow import ProjectWorkflowRead


class ProjectAgentAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: UUID
    prompt_id: UUID | None = None
    temperature: float = Field(default=0.2, ge=0, le=2)
    max_tokens: int = Field(default=4096, ge=1, le=32000)
    skill_ids: list[UUID] = Field(default_factory=list, max_length=100)
    allowed_mcp_ids: list[UUID] = Field(default_factory=list, max_length=100)
    mcp_tools_json: dict[str, list[str]] = Field(default_factory=dict)
    parent_agent_ids: list[UUID] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def unique_assignments(self):
        if len(set(self.skill_ids)) != len(self.skill_ids) or len(set(self.allowed_mcp_ids)) != len(self.allowed_mcp_ids):
            raise ValueError("Las asignaciones no pueden repetirse.")
        if len(set(self.parent_agent_ids)) != len(self.parent_agent_ids) or self.agent_id in self.parent_agent_ids:
            raise ValueError("Los agentes padre no pueden repetirse ni ser el propio agente.")
        if set(self.mcp_tools_json) != {str(item) for item in self.allowed_mcp_ids}:
            raise ValueError("Las tools deben corresponder exactamente a los MCP seleccionados.")
        return self


ExecutionTarget = Literal["client", "backend"]


class ProjectWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_draft: bool = False
    expected_draft_revision: int | None = Field(default=None, ge=0)
    expected_published_version: int | None = Field(default=None, ge=0)

    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=10000)
    execution_target: ExecutionTarget = "client"
    response_output_dir: str | None = Field(default=None, max_length=260)
    system_prompt_id: UUID | None = None
    agents: list[ProjectAgentAssignment] = Field(default_factory=list, max_length=100)
    prompt_ids: list[UUID] = Field(default_factory=list, max_length=100)
    skill_ids: list[UUID] = Field(default_factory=list, max_length=100)
    provider_kinds: list[str] = Field(default_factory=list, max_length=50)
    allowed_mcp_ids: list[UUID] = Field(default_factory=list, max_length=100)
    mcp_tools_json: dict[str, list[str]] = Field(default_factory=dict)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("El nombre del proyecto no puede estar vacío.")
        return value.strip()

    @field_validator("response_output_dir")
    @classmethod
    def validate_output_dir(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return value
        value = value.replace("\\", "/")
        if value.split("/")[0].lower() == ".argos" or value.startswith("/") or ":" in value or "\0" in value or any(
            part in ("", ".", "..") for part in value.split("/")
        ):
            raise ValueError("La carpeta de salida debe ser una ruta relativa dentro del proyecto.")
        return value

    @model_validator(mode="after")
    def validate_assignments(self):
        for ids in ([item.agent_id for item in self.agents], self.prompt_ids, self.skill_ids, self.allowed_mcp_ids, self.provider_kinds):
            if len(set(ids)) != len(ids):
                raise ValueError("Las asignaciones no pueden repetirse.")
        if set(self.mcp_tools_json) != {str(item) for item in self.allowed_mcp_ids}:
            raise ValueError("Las tools deben corresponder exactamente a los MCP del proyecto.")
        if self.is_draft:
            return self
        if self.system_prompt_id is not None and self.system_prompt_id not in self.prompt_ids:
            raise ValueError("El prompt SYSTEM debe estar asignado al proyecto.")
        for agent in self.agents:
            if agent.prompt_id is not None and agent.prompt_id not in self.prompt_ids:
                raise ValueError("El prompt del agente debe estar asignado al proyecto.")
            if not set(agent.skill_ids).issubset(self.skill_ids):
                raise ValueError("Las skills del agente deben estar asignadas al proyecto.")
            if not set(agent.allowed_mcp_ids).issubset(self.allowed_mcp_ids):
                raise ValueError("Los MCP del agente deben estar asignados al proyecto.")
            assigned = {item.agent_id for item in self.agents}
            if not set(agent.parent_agent_ids).issubset(assigned):
                raise ValueError("Los agentes padre deben estar asignados al proyecto.")
        return self


class ProjectCreateOrUpdate(ProjectWrite):
    pass


class ProjectRead(ProjectWrite):
    id: UUID
    owner_id: UUID
    created_at: datetime
    updated_at: datetime
    response_output_dir: str = ""


class ProjectAgentEffective(BaseModel):
    project_id: UUID
    agent_id: UUID
    prompt_id: UUID | None
    skill_ids: list[UUID]
    allowed_mcp_ids: list[UUID]
    mcp_tools_json: dict[str, list[str]]


class ProjectBundleAgent(BaseModel):
    id: UUID
    name: str
    role: str
    description: str | None
    version: int
    prompt_id: UUID | None
    skill_ids: list[UUID]
    mcp_tools_json: dict[str, list[str]]
    tools: list[str]
    requires_approval: bool
    routing_instructions: str
    agent_sections: dict[str, str]
    template_content: str
    response_template: str = ""
    response_template_name: str = ""
    temperature: float = Field(default=0.2, ge=0, le=2)
    max_tokens: int = Field(default=4096, ge=1, le=32000)
    parent_agent_ids: list[UUID] = Field(default_factory=list)


class ProjectBundleProvider(BaseModel):
    kind: str
    display_name: str
    base_url: str | None
    auth_type: str = "api_key"
    is_local: bool = False


class ProjectBundlePrompt(BaseModel):
    id: UUID
    slug: str
    name: str
    description: str | None
    version: int
    prompt_type: Literal["system", "user"]
    system_prompt: str
    user_prompt_template: str
    output_schema_json: dict[str, Any] | None
    tools: list[str]


class ProjectBundleSkill(BaseModel):
    id: UUID
    name: str
    title: str
    description: str | None
    format: str
    entrypoint: str
    files: dict[str, str]
    tools: list[str]
    mcp_tools_json: dict[str, list[str]]
    install_command: str


class ProjectBundleMCP(BaseModel):
    id: UUID
    name: str
    description: str
    transport_type: str
    enabled_tools: list[str]
    install_command: str


class ProjectBundleKnowledgeChunk(BaseModel):
    id: UUID
    agent_id: UUID | None
    source_name: str
    content: str
    chunk_index: int | None


class ProjectInstallRequirement(BaseModel):
    kind: Literal["provider", "mcp_server", "skill"]
    id: UUID
    name: str
    action: str
    command: str = ""


class ProjectInstallation(BaseModel):
    """Installation prompt and requirements derived from the published project; `version` changes when they do."""

    version: str
    prompt: str
    requirements: list[ProjectInstallRequirement]


class ProjectBundleRag(BaseModel):
    """RAG assigned to the project. Only the base URL is shared; the access token is configured locally in the extension."""

    id: UUID
    name: str
    base_url: str


class ProjectBundle(BaseModel):
    """Installable snapshot of a project. Secrets and API keys are never included; install commands are shown to the user for approval."""

    bundle_version: Literal[2] = 2
    project: ProjectRead
    agents: list[ProjectBundleAgent]
    prompts: list[ProjectBundlePrompt]
    skills: list[ProjectBundleSkill]
    mcp_servers: list[ProjectBundleMCP]
    providers: list[ProjectBundleProvider]
    workflows: list[ProjectWorkflowRead]
    knowledge: list[ProjectBundleKnowledgeChunk]
    rag: ProjectBundleRag | None = None
    installation: ProjectInstallation | None = None
