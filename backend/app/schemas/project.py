from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ProjectAgentAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: UUID
    prompt_id: UUID | None = None
    skill_ids: list[UUID] = Field(default_factory=list, max_length=100)
    allowed_mcp_ids: list[UUID] = Field(default_factory=list, max_length=100)
    mcp_tools_json: dict[str, list[str]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def unique_assignments(self):
        if len(set(self.skill_ids)) != len(self.skill_ids) or len(set(self.allowed_mcp_ids)) != len(self.allowed_mcp_ids):
            raise ValueError("Las asignaciones no pueden repetirse.")
        if set(self.mcp_tools_json) != {str(item) for item in self.allowed_mcp_ids}:
            raise ValueError("Las tools deben corresponder exactamente a los MCP seleccionados.")
        return self


class ProjectWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=10000)
    agents: list[ProjectAgentAssignment] = Field(default_factory=list, max_length=100)
    prompt_ids: list[UUID] = Field(default_factory=list, max_length=100)
    skill_ids: list[UUID] = Field(default_factory=list, max_length=100)
    model_ids: list[UUID] = Field(default_factory=list, max_length=100)
    allowed_mcp_ids: list[UUID] = Field(default_factory=list, max_length=100)
    mcp_tools_json: dict[str, list[str]] = Field(default_factory=dict)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("El nombre del proyecto no puede estar vacío.")
        return value.strip()

    @model_validator(mode="after")
    def validate_assignments(self):
        for ids in ([item.agent_id for item in self.agents], self.prompt_ids, self.skill_ids, self.allowed_mcp_ids, self.model_ids):
            if len(set(ids)) != len(ids):
                raise ValueError("Las asignaciones no pueden repetirse.")
        if set(self.mcp_tools_json) != {str(item) for item in self.allowed_mcp_ids}:
            raise ValueError("Las tools deben corresponder exactamente a los MCP del proyecto.")
        for agent in self.agents:
            if agent.prompt_id is not None and agent.prompt_id not in self.prompt_ids:
                raise ValueError("El prompt del agente debe estar asignado al proyecto.")
            if not set(agent.skill_ids).issubset(self.skill_ids):
                raise ValueError("Las skills del agente deben estar asignadas al proyecto.")
            if not set(agent.allowed_mcp_ids).issubset(self.allowed_mcp_ids):
                raise ValueError("Los MCP del agente deben estar asignados al proyecto.")
        return self


class ProjectRead(ProjectWrite):
    id: UUID
    owner_id: UUID
    created_at: datetime
    updated_at: datetime


class ProjectAgentEffective(BaseModel):
    project_id: UUID
    agent_id: UUID
    prompt_id: UUID | None
    skill_ids: list[UUID]
    allowed_mcp_ids: list[UUID]
    mcp_tools_json: dict[str, list[str]]
