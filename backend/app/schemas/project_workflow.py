from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class WorkflowTransition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_step_id: UUID
    condition: str = Field(min_length=1, max_length=2000)


class WorkflowStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    name: str = Field(min_length=1, max_length=200)
    instructions: str = Field(default="", max_length=20000)
    agent_ids: list[UUID] = Field(min_length=1, max_length=20)
    transitions: list[WorkflowTransition] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_step(self):
        if not self.name.strip():
            raise ValueError("El nombre del paso no puede estar vacío.")
        if len(set(self.agent_ids)) != len(self.agent_ids):
            raise ValueError("Un agente no puede repetirse en el mismo paso.")
        if any(not transition.condition.strip() for transition in self.transitions):
            raise ValueError("La condición de una transición no puede estar vacía.")
        return self


class ProjectWorkflowDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    router_agent_id: UUID
    initial_step_id: UUID
    steps: list[WorkflowStep] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_graph(self):
        if not self.name.strip():
            raise ValueError("El nombre del flujo no puede estar vacío.")
        ids = [step.id for step in self.steps]
        if len(set(ids)) != len(ids):
            raise ValueError("Los identificadores de los pasos no pueden repetirse.")
        if self.initial_step_id not in ids:
            raise ValueError("El paso inicial debe existir en el flujo.")
        if any(transition.target_step_id not in ids for step in self.steps for transition in step.transitions):
            raise ValueError("Las transiciones deben apuntar a pasos del flujo.")
        return self

    def agent_ids(self) -> set[UUID]:
        return {self.router_agent_id, *(agent for step in self.steps for agent in step.agent_ids)}


class ProjectWorkflowUpdate(ProjectWorkflowDefinition):
    expected_version: int = Field(ge=1)


class ProjectWorkflowRead(ProjectWorkflowDefinition):
    id: UUID
    project_id: UUID
    version: int
