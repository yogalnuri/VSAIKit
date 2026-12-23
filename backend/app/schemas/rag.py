from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domain.rag import DEFAULT_RAG_BASE_URL


class RagDefinitionWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    base_url: str = Field(default=DEFAULT_RAG_BASE_URL, min_length=1, max_length=500)


class RagDefinitionRead(BaseModel):
    id: UUID
    name: str
    description: str
    base_url: str
    embedding_model: str
    project_count: int
    project_ids: list[UUID] = Field(default_factory=list)


class ProjectRagAssign(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rag_definition_id: UUID | None = None
