"""Validation of execution trace access policy and resource provenance."""

from typing import Any, Literal
from uuid import UUID

from app.domain.authorization import ResourceType


class WorkflowAccessError(Exception):
    pass


def execution_trace_policy(
    trace: list[dict[str, Any]],
) -> tuple[Literal["none", "global", "project"], set[tuple[ResourceType, UUID]]]:
    # Los historiales anteriores al etiquetado pueden contener datos del corpus global.
    scope: Literal["none", "global", "project"] = "global"
    resources: set[tuple[ResourceType, UUID]] = set()
    if not isinstance(trace, list):
        raise WorkflowAccessError("Invalid execution trace")
    if trace and isinstance(trace[0], dict) and trace[0].get("event") == "identity_access_policy":
        marker = trace[0]
        if type(marker.get("version")) is not int or (
            marker["version"] == 1 and marker.get("knowledge") not in ("none", "global")
        ) or (
            marker["version"] == 2 and marker.get("knowledge") != "project"
        ) or marker["version"] not in (1, 2):
            raise WorkflowAccessError("Invalid execution policy")
        scope = marker["knowledge"]
        if scope == "project":
            try:
                UUID(marker["project_id"])
            except (KeyError, ValueError, TypeError, AttributeError) as exc:
                raise WorkflowAccessError("Invalid execution project") from exc
    for event in trace:
        if not isinstance(event, dict):
            raise WorkflowAccessError("Invalid execution trace")
        if event.get("event") == "identity_resource_access":
            try:
                entries = event["resources"]
                if not isinstance(entries, list):
                    raise ValueError("Invalid resources")
                for entry in entries:
                    resources.add((ResourceType(entry["type"]), UUID(entry["id"])))
            except (KeyError, TypeError, ValueError, AttributeError) as exc:
                raise WorkflowAccessError("Invalid execution resource record") from exc
    return scope, resources


def execution_project(trace: list[dict[str, Any]]) -> UUID | None:
    scope, _ = execution_trace_policy(trace)
    return UUID(trace[0]["project_id"]) if scope == "project" else None
