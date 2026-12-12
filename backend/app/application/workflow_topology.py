"""Framework-independent workflow transitions."""

from app.application.workflow_state import AgentWorkflowState

NODES = ("router_gate", "router", "human_review", "complete")

ENTRY_TARGETS = ("router_gate", "router")
CONDITIONAL_TRANSITIONS = (
    ("router_gate", "_gate_route", {"review": "human_review", "continue": "router"}),
)
DIRECT_TRANSITIONS = (
    ("router", "complete"), ("human_review", None), ("complete", None),
)


def entry_node(state: AgentWorkflowState) -> str:
    return state["entry_node"]
