from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator


class ExecutionModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=64)
    model_identifier: str = Field(min_length=1, max_length=200)
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int = Field(default=4096, ge=1, le=32000)


class ExecutionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket_text: str = Field(min_length=1, max_length=50000)
    workflow_type: Literal["auto", "incidencia", "requerimiento", "consulta"] = "auto"
    workspace_context: dict[str, Any] = Field(default_factory=dict)
    model: ExecutionModel | None = None
    project_id: UUID | None = None
    mcp_server_ids: list[UUID] | None = Field(default=None, max_length=100)

    @field_validator("ticket_text")
    @classmethod
    def ticket_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Ticket must not be blank")
        return value


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approved: StrictBool
    feedback: str | None = Field(default=None, max_length=10000)


class ExecutionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    input_ticket: str
    workflow_type: str
    status: str
    trace_json: list[Any]
    final_output_json: dict[str, Any] | None
    total_tokens: int
    estimated_cost_usd: float
    created_at: datetime
    updated_at: datetime
