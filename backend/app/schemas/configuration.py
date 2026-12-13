from datetime import datetime
from typing import Annotated, Any, ClassVar, Literal
from uuid import UUID
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain.skill_package import SkillFormat, validate_skill_package
from app.domain.skill_template import FIELD_NAMES as SKILL_FIELDS, adapt_skill_document, render_skill_document
from app.domain.model_catalog import CatalogSource, ModelSource, catalog_presentation

class Schema(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")


class UpdateSchema(Schema):
    nullable_fields: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode="after")
    def reject_unexpected_nulls(self):
        for field in self.model_fields_set - self.nullable_fields:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class ReadSchema(Schema):
    id: UUID
    created_at: datetime
    updated_at: datetime


class LLMModelCreate(Schema):
    name: str = Field(min_length=1, max_length=1024)
    provider: str = Field(min_length=1, max_length=50)
    model_identifier: str = Field(min_length=1, max_length=1024)
    temperature: float = 0.2
    max_tokens: int = Field(default=4096, gt=0)
    is_default: bool = False


class LLMModelUpdate(UpdateSchema):
    name: str | None = Field(default=None, min_length=1, max_length=1024)
    provider: str | None = Field(default=None, min_length=1, max_length=50)
    model_identifier: str | None = Field(default=None, min_length=1, max_length=1024)
    temperature: float | None = None
    max_tokens: int | None = Field(default=None, gt=0)
    is_default: bool | None = None


class LLMModelRead(LLMModelCreate, ReadSchema):
    catalog_source: CatalogSource | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    is_available: bool = True
    endpoints: list[str] = Field(default_factory=list)
    publisher: str = ""
    modality: str | None = None
    max_completion_tokens: int | None = None
    context_length: int | None = None
    description: str | None = None

    @model_validator(mode="after")
    def derive_catalog_presentation(self):
        presentation = catalog_presentation(self.metadata_json, self.provider)
        self.publisher = presentation.publisher
        self.modality = presentation.modality
        self.max_completion_tokens = presentation.max_completion_tokens
        self.context_length = presentation.context_length
        self.description = presentation.description
        return self


class LLMModelPage(Schema):
    items: list[LLMModelRead]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    source: ModelSource | None = None
    query: str = ""


class ModelCatalogSync(Schema):
    source: CatalogSource


class ModelCatalogStatus(Schema):
    source: CatalogSource
    synced_at: datetime | None
    last_error: str | None


class PromptSections(Schema):
    role: str = ""
    objective: str = ""
    context_rule: str = ""
    style_rule: str = ""
    domain_rules: str = ""
    technical_summary: str = ""
    affected_components: str = ""
    estimation: str = ""
    risks: str = ""
    example_input: str = ""
    example_output: str = ""
    user_instruction: str = ""
    title: str = ""
    client_description: str = ""
    architecture_context: str = ""
    legacy_system: str = ""
    legacy_user: str = ""
    legacy_documentation: str = ""

    @model_validator(mode="after")
    def limit_total_content(self):
        if sum(len(value) for value in self.model_dump().values()) > 600000:
            raise ValueError("El contenido total del prompt no puede superar 600000 caracteres.")
        return self


PromptTool = Annotated[str, Field(min_length=1, max_length=100)]
PromptVariable = Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$", max_length=100)]


class PromptCreate(Schema):
    is_draft: bool = False
    template_content: str = Field(default="", max_length=1000000)
    name: str = Field(default="", max_length=100)
    description: str | None = Field(default=None, max_length=4000)
    tools: list[PromptTool] = Field(default_factory=list, max_length=64)
    variables: list[PromptVariable] = Field(default_factory=list, max_length=64)
    prompt_sections: PromptSections = Field(default_factory=PromptSections)
    slug: str = Field(min_length=1, max_length=100)
    version: int = Field(default=1, ge=1)
    system_prompt: str = ""
    user_prompt_template: str = ""
    output_schema_json: dict[str, Any] | None = None
    is_active: bool = True


class PromptUpdate(UpdateSchema):
    expected_draft_revision: int | None = Field(default=None, ge=1)
    is_draft: bool | None = None
    template_content: str | None = Field(default=None, max_length=1000000)
    nullable_fields = frozenset({"output_schema_json", "description"})
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=4000)
    tools: list[PromptTool] | None = Field(default=None, max_length=64)
    variables: list[PromptVariable] | None = Field(default=None, max_length=64)
    prompt_sections: PromptSections | None = None
    expected_version: int | None = Field(default=None, ge=1)
    source_version: int | None = Field(default=None, ge=1)
    slug: str | None = Field(default=None, min_length=1, max_length=100)
    version: int | None = Field(default=None, ge=1)
    system_prompt: str | None = None
    user_prompt_template: str | None = None
    output_schema_json: dict[str, Any] | None = None
    is_active: bool | None = None


class PromptRead(PromptCreate, ReadSchema):
    deleted_at: datetime | None = None
    can_modify: bool = False


class PromptVersionSummary(Schema):
    version: int
    source_version: int | None
    created_at: datetime
    is_draft: bool


class PromptVersionRead(PromptRead):
    current_version: int
    source_version: int | None


class MCPServerCreate(Schema):
    is_draft: bool = False
    name: str = Field(min_length=1, max_length=1024)
    description: str = Field(default="", max_length=4000)
    deployment_type: Literal["local", "remote"] = "local"
    registry_id: UUID | None = None
    transport_type: Literal["stdio", "sse", "streamable-http"]
    command_or_url: str = Field(min_length=1, max_length=2048)
    args_json: list[str] = Field(default_factory=list)
    env_vars_json: dict[str, str] = Field(default_factory=dict)
    enabled_tools_json: list[str] = Field(default_factory=list)
    headers_json: dict[str, str] = Field(default_factory=dict)
    is_active: bool = True

    @model_validator(mode="after")
    def validate_connection(self):
        if "deployment_type" not in self.model_fields_set:
            self.deployment_type = "local" if self.transport_type == "stdio" else "remote"
        if self.deployment_type == "remote" and self.transport_type == "stdio":
            raise ValueError("Un MCP remoto debe utilizar SSE o Streamable HTTP.")
        if self.transport_type != "stdio":
            url = urlsplit(self.command_or_url)
            if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or url.fragment or any(
                char in self.command_or_url for char in ("{", "}", "\r", "\n")
            ):
                raise ValueError("Configura una URL MCP HTTP/HTTPS completa, sin credenciales ni variables pendientes.")
        if any(not key or any(char in key + value for char in ("\r", "\n")) for key, value in self.headers_json.items()):
            raise ValueError("Las cabeceras HTTP no pueden contener saltos de línea.")
        return self


class MCPServerUpdate(UpdateSchema):
    is_draft: bool | None = None
    expected_draft_revision: int | None = Field(default=None, ge=1)
    nullable_fields = frozenset({"registry_id"})
    name: str | None = Field(default=None, min_length=1, max_length=1024)
    description: str | None = Field(default=None, max_length=4000)
    deployment_type: Literal["local", "remote"] | None = None
    registry_id: UUID | None = None
    transport_type: Literal["stdio", "sse", "streamable-http"] | None = None
    command_or_url: str | None = Field(default=None, min_length=1, max_length=2048)
    args_json: list[str] | None = None
    env_vars_json: dict[str, str] | None = None
    enabled_tools_json: list[str] | None = None
    headers_json: dict[str, str] | None = None
    is_active: bool | None = None


class MCPServerRead(MCPServerCreate, ReadSchema):
    discovered_tools_json: list[dict[str, Any]] = Field(default_factory=list)


class MCPRegistryRead(ReadSchema):
    registry_name: str
    title: str
    description: str
    version: str
    packages: list[dict[str, Any]]
    remotes: list[dict[str, Any]]
    metadata_json: dict[str, Any]
    is_available: bool


class MCPRegistryPage(Schema):
    items: list[MCPRegistryRead]
    total: int
    page: int
    page_size: int
    kind: Literal["local", "remote", "unconfigured"]
    query: str = ""


class MCPRegistryStatus(Schema):
    synced_at: datetime | None = None
    last_error: str | None = None


class MCPToolRead(Schema):
    name: str
    description: str | None
    inputSchema: dict[str, Any]


class AgentSections(Schema):
    technical_role: str = Field(default="", max_length=200000)
    objective: str = Field(default="", max_length=200000)
    stack: str = Field(default="", max_length=200000)
    architecture: str = Field(default="", max_length=200000)
    standards: str = Field(default="", max_length=200000)
    analysis: str = Field(default="", max_length=200000)
    planning: str = Field(default="", max_length=200000)
    implementation: str = Field(default="", max_length=200000)
    verification: str = Field(default="", max_length=200000)
    do: str = Field(default="", max_length=200000)
    dont: str = Field(default="", max_length=200000)
    human_in_the_loop: str = Field(default="", max_length=200000)
    change_summary: str = Field(default="", max_length=200000)
    verification_results: str = Field(default="", max_length=200000)
    next_steps: str = Field(default="", max_length=200000)
    legacy_instructions: str = Field(default="", max_length=200000)

    @model_validator(mode="after")
    def limit_total_content(self):
        if sum(len(value) for value in self.model_dump().values()) > 200000:
            raise ValueError("El contenido total del agente no puede superar 200000 caracteres.")
        return self


AgentTool = Annotated[str, Field(min_length=1, max_length=100)]


class AgentCreate(Schema):
    is_draft: bool = False
    template_content: str = Field(default="", max_length=210000)
    tools: list[AgentTool] = Field(default_factory=list, max_length=64)
    agent_sections: AgentSections = Field(default_factory=AgentSections)
    name: str = Field(min_length=1, max_length=100)
    role: str = Field(min_length=1, max_length=50)
    description: str | None = None
    llm_model_id: UUID | None = None
    prompt_id: UUID | None = None
    allowed_mcp_ids: list[UUID] = Field(default_factory=list)
    mcp_tools_json: dict[str, list[str]] = Field(default_factory=dict)
    requires_approval: bool = False
    routing_instructions: str = Field(default="", max_length=20000)
    response_template: str = Field(default="", max_length=100000)
    response_template_name: str = Field(default="", max_length=255)


class AgentUpdate(UpdateSchema):
    expected_draft_revision: int | None = Field(default=None, ge=1)
    nullable_fields = frozenset({"description", "llm_model_id", "prompt_id"})
    is_draft: bool | None = None
    template_content: str | None = Field(default=None, max_length=210000)
    tools: list[AgentTool] | None = Field(default=None, max_length=64)
    agent_sections: AgentSections | None = None
    expected_version: int | None = Field(default=None, ge=1)
    source_version: int | None = Field(default=None, ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=100)
    role: str | None = Field(default=None, min_length=1, max_length=50)
    description: str | None = None
    llm_model_id: UUID | None = None
    prompt_id: UUID | None = None
    allowed_mcp_ids: list[UUID] | None = None
    mcp_tools_json: dict[str, list[str]] | None = None
    requires_approval: bool | None = None
    routing_instructions: str | None = Field(default=None, max_length=20000)
    response_template: str | None = Field(default=None, max_length=100000)
    response_template_name: str | None = Field(default=None, max_length=255)


class AgentRead(AgentCreate, ReadSchema):
    deleted_at: datetime | None = None
    can_modify: bool = False
    version: int = Field(default=1, ge=1)


class AgentVersionSummary(Schema):
    version: int
    source_version: int | None
    created_at: datetime
    is_draft: bool


class AgentVersionRead(AgentRead):
    current_version: int
    source_version: int | None


class SkillSections(Schema):
    use_case_1: str = ""
    use_case_2: str = ""
    exclusions: str = ""
    references: str = ""
    assets: str = ""
    scripts: str = ""
    inspection: str = ""
    model_generation: str = ""
    schema_generation: str = ""
    router_generation: str = ""
    registration: str = ""
    testing: str = ""
    validation: str = ""
    type_quality: str = ""
    sensitive_quality: str = ""
    test_quality: str = ""
    legacy_instructions: str = ""
    legacy_metadata: str = ""
    legacy_description: str = ""

    @model_validator(mode="after")
    def limit_total_content(self):
        if sum(len(value) for value in self.model_dump().values()) > 200000:
            raise ValueError("El contenido de la skill no puede superar 200000 caracteres.")
        return self


SkillTool = Annotated[str, Field(min_length=1, max_length=100)]


class SkillMetadata(Schema):
    title: str = Field(default="", max_length=200)
    license: str = Field(default="MIT", max_length=100)
    compatibility: str = Field(default="", max_length=2000)
    tools: list[SkillTool] = Field(default_factory=list, max_length=64)


class SkillCreate(SkillMetadata):
    allowed_mcp_ids: list[UUID] = Field(default_factory=list)
    mcp_tools_json: dict[str, list[str]] = Field(default_factory=dict)
    is_draft: bool = False
    template_content: str = Field(default="", max_length=262144)
    name: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    description: str | None = Field(default=None, max_length=1024)
    skill_sections: SkillSections = Field(default_factory=SkillSections)
    format: SkillFormat
    entrypoint: str = Field(min_length=1, max_length=512)
    files: dict[str, str]
    is_active: bool = True

    @model_validator(mode="after")
    def validate_package(self):
        if "skill_sections" not in self.model_fields_set or not self.skill_sections.model_fields_set:
            metadata, sections = adapt_skill_document(self.files.get(self.entrypoint, ""))
            self.skill_sections = SkillSections.model_validate(sections)
            details = SkillMetadata.model_validate({
                "title": self.title or metadata.get("title", self.name),
                "license": self.license if "license" in self.model_fields_set else metadata.get("license", self.license),
                "compatibility": self.compatibility if "compatibility" in self.model_fields_set else metadata.get("compatibility", ""),
                "tools": self.tools if "tools" in self.model_fields_set else metadata.get("allowed-tools", "").split(),
            })
            for key, value in details.model_dump().items():
                setattr(self, key, value)
        if not self.is_draft and not any(
            getattr(self.skill_sections, key).strip()
            for key in SKILL_FIELDS if key not in ("legacy_metadata", "legacy_description")
        ):
            raise ValueError("Completa las instrucciones de la skill antes de publicarla.")
        self.title = self.title or self.name
        self.template_content = render_skill_document(
            self.name, self.description, self.title, self.license, self.compatibility,
            "", self.tools, self.skill_sections.model_dump(),
        )
        self.files = {**self.files, self.entrypoint: self.template_content}
        validate_skill_package(
            self.format, self.entrypoint, self.files, allow_empty_entrypoint=self.is_draft
        )
        return self


class SkillUpdate(UpdateSchema):
    expected_draft_revision: int | None = Field(default=None, ge=1)
    allowed_mcp_ids: list[UUID] | None = None
    mcp_tools_json: dict[str, list[str]] | None = None
    is_draft: bool | None = None
    template_content: str | None = Field(default=None, max_length=262144)
    nullable_fields = frozenset({"description"})
    name: str | None = Field(default=None, min_length=1, max_length=64, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    description: str | None = Field(default=None, max_length=1024)
    title: str | None = Field(default=None, max_length=200)
    license: str | None = Field(default=None, max_length=100)
    compatibility: str | None = Field(default=None, max_length=2000)
    tools: list[SkillTool] | None = Field(default=None, max_length=64)
    skill_sections: SkillSections | None = None
    format: SkillFormat | None = None
    entrypoint: str | None = Field(default=None, min_length=1, max_length=512)
    files: dict[str, str] | None = None
    is_active: bool | None = None


class SkillRead(SkillCreate, ReadSchema):
    deleted_at: datetime | None = None
