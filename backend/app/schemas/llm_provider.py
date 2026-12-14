from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class LLMProviderCreate(BaseModel):
    kind: str = Field(pattern=r"^[a-z][a-z0-9_]{1,49}$")
    display_name: str = Field(min_length=1, max_length=200)
    base_url: str | None = Field(default=None, max_length=500)
    enabled: bool = True
    notes: str = ""


class LLMProviderUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    base_url: str | None = Field(default=None, max_length=500)
    enabled: bool | None = None
    notes: str | None = None


class LLMProviderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: str
    display_name: str
    base_url: str | None
    enabled: bool
    notes: str
