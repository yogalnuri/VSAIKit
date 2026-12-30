"""Validation of execution trace access policy and resource provenance."""

from typing import Any, Literal
from uuid import UUID

from app.domain.authorization import ResourceType


class WorkflowAccessError(Exception):
    pass


def execution_trace_resources(trace: list[dict[str, Any]]) -> set[tuple[ResourceType, UUID]]:
    # Los marcadores de política v1/v2 de ejecuciones antiguas se validan y se ignoran.
    resources: set[tuple[ResourceType, UUID]] = set()
    if not isinstance(trace, list):
        raise WorkflowAccessError("Invalid execution trace")
    if trace and isinstance(trace[0], dict) and trace[0].get("event") == "identity_access_policy":
        marker = trace[0]
        if type(marker.get("version")) is not int or marker["version"] not in (1, 2):
            raise WorkflowAccessError("Invalid execution policy")
        if marker.get("knowledge") not in ("none", "global", "project"):
            raise WorkflowAccessError("Invalid execution policy")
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
    return resources
