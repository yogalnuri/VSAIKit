from datetime import datetime
from typing import Any, ClassVar, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain.skill_package import SkillFormat, validate_skill_package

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
    name: str = Field(min_length=1, max_length=100)
    provider: str = Field(min_length=1, max_length=50)
    model_identifier: str = Field(min_length=1, max_length=150)
    temperature: float = 0.2
    max_tokens: int = Field(default=4096, gt=0)
    is_default: bool = False


class LLMModelUpdate(UpdateSchema):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    provider: str | None = Field(default=None, min_length=1, max_length=50)
    model_identifier: str | None = Field(default=None, min_length=1, max_length=150)
    temperature: float | None = None
    max_tokens: int | None = Field(default=None, gt=0)
    is_default: bool | None = None


class LLMModelRead(LLMModelCreate, ReadSchema):
    pass


class PromptCreate(Schema):
    slug: str = Field(min_length=1, max_length=100)
    version: int = Field(default=1, ge=1)
    system_prompt: str = Field(min_length=1)
    user_prompt_template: str = Field(min_length=1)
    output_schema_json: dict[str, Any] | None = None
    is_active: bool = True


class PromptUpdate(UpdateSchema):
    nullable_fields = frozenset({"output_schema_json"})
    slug: str | None = Field(default=None, min_length=1, max_length=100)
    version: int | None = Field(default=None, ge=1)
    system_prompt: str | None = Field(default=None, min_length=1)
    user_prompt_template: str | None = Field(default=None, min_length=1)
    output_schema_json: dict[str, Any] | None = None
    is_active: bool | None = None


class PromptRead(PromptCreate, ReadSchema):
    pass


class MCPServerCreate(Schema):
    name: str = Field(min_length=1, max_length=100)
    transport_type: Literal["stdio", "sse"]
    command_or_url: str = Field(min_length=1, max_length=500)
    args_json: list[str] = Field(default_factory=list)
    env_vars_json: dict[str, str] = Field(default_factory=dict)
    enabled_tools_json: list[str] = Field(default_factory=list)
    is_active: bool = True


class MCPServerUpdate(UpdateSchema):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    transport_type: Literal["stdio", "sse"] | None = None
    command_or_url: str | None = Field(default=None, min_length=1, max_length=500)
    args_json: list[str] | None = None
    env_vars_json: dict[str, str] | None = None
    enabled_tools_json: list[str] | None = None
    is_active: bool | None = None


class MCPServerRead(MCPServerCreate, ReadSchema):
    pass


class MCPToolRead(Schema):
    name: str
    description: str | None
    inputSchema: dict[str, Any]


class AgentCreate(Schema):
    name: str = Field(min_length=1, max_length=100)
    role: str = Field(min_length=1, max_length=50)
    description: str | None = None
    llm_model_id: UUID
    prompt_id: UUID
    allowed_mcp_ids: list[UUID] = Field(default_factory=list)
    requires_approval: bool = False


class AgentUpdate(UpdateSchema):
    nullable_fields = frozenset({"description"})
    name: str | None = Field(default=None, min_length=1, max_length=100)
    role: str | None = Field(default=None, min_length=1, max_length=50)
    description: str | None = None
    llm_model_id: UUID | None = None
    prompt_id: UUID | None = None
    allowed_mcp_ids: list[UUID] | None = None
    requires_approval: bool | None = None


class AgentRead(AgentCreate, ReadSchema):
    pass


class SkillCreate(Schema):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = None
    format: SkillFormat
    entrypoint: str = Field(min_length=1, max_length=512)
    files: dict[str, str]
    is_active: bool = True

    @model_validator(mode="after")
    def validate_package(self):
        validate_skill_package(self.format, self.entrypoint, self.files)
        return self


class SkillUpdate(UpdateSchema):
    nullable_fields = frozenset({"description"})
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = None
    format: SkillFormat | None = None
    entrypoint: str | None = Field(default=None, min_length=1, max_length=512)
    files: dict[str, str] | None = None
    is_active: bool | None = None


class SkillRead(SkillCreate, ReadSchema):
    pass
