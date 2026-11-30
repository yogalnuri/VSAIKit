from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class RouterOutput(StrictOutput):
    ticket_type: Literal["INCIDENCIA", "REQUERIMIENTO", "CONSULTA"]
    priority: Literal["ALTA", "MEDIA", "BAJA"]
    next_agents: list[str]
    reasoning: str


class TaskEstimate(StrictOutput):
    title: str
    hours_min: float = Field(ge=0)
    hours_max: float = Field(ge=0)
    risk: str

    @model_validator(mode="after")
    def validate_hours(self):
        if self.hours_max < self.hours_min:
            raise ValueError("hours_max must be greater than or equal to hours_min")
        return self


class ArchitectOutput(StrictOutput):
    summary: str
    affected_components: list[str]
    mermaid_diagram: str
    tasks: list[TaskEstimate]


class FilePatch(StrictOutput):
    file_path: str
    search_block: str
    replace_block: str
    is_new_file: bool


class DeveloperOutput(StrictOutput):
    explanation: str
    file_patches: list[FilePatch]
    unit_tests_code: str
