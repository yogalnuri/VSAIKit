from typing import Any, Literal, NotRequired, TypedDict


class AgentWorkflowState(TypedDict):
    execution_id: str
    ticket_text: str
    workspace_context: dict[str, Any]
    knowledge_summary: str | None
    agent_outputs: list[dict[str, Any]]
    final_output: str | None
    approval_status: Literal["pending", "approved", "rejected"] | None
    human_feedback: str | None
    events_log: list[dict[str, Any]]
    total_tokens: int
    total_cost: float
    entry_node: str
    pending_role: str | None
    run_options: NotRequired[dict[str, Any]]
