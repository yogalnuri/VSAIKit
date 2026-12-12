"""LangGraph adapter for the application workflow's node transitions."""

from langgraph.graph import END, START, StateGraph
from app.application.workflow import AgentWorkflow
from app.application.workflow_state import AgentWorkflowState
from app.application.workflow_topology import (
    CONDITIONAL_TRANSITIONS, DIRECT_TRANSITIONS, ENTRY_TARGETS, NODES, entry_node,
)


class LangGraphWorkflowRunner:
    def __init__(self, workflow: AgentWorkflow):
        builder = StateGraph(AgentWorkflowState)
        for name in NODES:
            builder.add_node(name, getattr(workflow, f"_{name}"))
        builder.add_conditional_edges(START, entry_node, {name: name for name in ENTRY_TARGETS})
        for source, selector, destinations in CONDITIONAL_TRANSITIONS:
            builder.add_conditional_edges(source, getattr(workflow, selector), destinations)
        for source, destination in DIRECT_TRANSITIONS:
            builder.add_edge(source, END if destination is None else destination)
        self._graph = builder.compile()

    async def run(self, state: AgentWorkflowState) -> AgentWorkflowState:
        return await self._graph.ainvoke(state)
