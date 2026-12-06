"""Framework-independent workflow transitions."""

from app.application.workflow_state import AgentWorkflowState

NODES = (
    "router_gate", "router", "knowledge_gate", "knowledge", "architect",
    "human_review", "developer_gate", "developer", "complete",
)

ENTRY_TARGETS = ("router_gate", "router", "knowledge", "architect", "developer_gate", "developer")
CONDITIONAL_TRANSITIONS = (
    ("router_gate", "_gate_route", {"review": "human_review", "continue": "router"}),
    ("knowledge_gate", "_gate_route", {"review": "human_review", "continue": "knowledge"}),
    ("knowledge", "_after_knowledge", {"complete": "complete", "architect": "architect"}),
    ("architect", "_gate_route", {"review": "human_review", "continue": "developer_gate"}),
    ("developer_gate", "_gate_route", {"review": "human_review", "continue": "developer"}),
)
DIRECT_TRANSITIONS = (
    ("router", "knowledge_gate"), ("human_review", None),
    ("developer", "complete"), ("complete", None),
)


def entry_node(state: AgentWorkflowState) -> str:
    return state["entry_node"]
