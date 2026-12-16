from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class LLMProviderUpdate(BaseModel):
    """The provider catalog is fixed; only availability can be changed."""

    enabled: bool


class LLMProviderModelRead(BaseModel):
    id: str
    name: str
    context_length: int | None


class LLMProviderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: str
    display_name: str
    base_url: str | None
    enabled: bool
    is_local: bool
    auth_type: str
    notes: str
