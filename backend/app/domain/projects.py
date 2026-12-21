from uuid import UUID

from app.domain.authorization import UserRole


class ProjectAssignmentError(Exception):
    pass


def can_manage_projects(role: UserRole) -> bool:
    return role in (UserRole.ADMINISTRATOR, UserRole.MANAGER)


def can_access_project(role: UserRole, actor_id: UUID, owner_id: UUID) -> bool:
    return role == UserRole.ADMINISTRATOR or (role == UserRole.MANAGER and actor_id == owner_id)


def merge_mcp_tools(
    standard: dict[str, list[str]], additions: dict[str, list[str]],
) -> dict[str, list[str]]:
    return {
        key: list(dict.fromkeys([*standard.get(key, []), *additions.get(key, [])]))
        for key in dict.fromkeys([*standard, *additions])
    }


ROUTER_ROLE = "router"
TYPE_1_ROLE = "subagente_tipo_1"
TYPE_2_ROLE = "subagente_tipo_2"
# Each role may only be attached to parents of exactly these roles.
ALLOWED_PARENT_ROLES = {
    ROUTER_ROLE: frozenset(),
    TYPE_1_ROLE: frozenset({ROUTER_ROLE}),
    TYPE_2_ROLE: frozenset({TYPE_1_ROLE}),
}


def require_agent_hierarchy(
    roles: dict[UUID, str], parents: dict[UUID, list[UUID]],
) -> None:
    has_router = ROUTER_ROLE in roles.values()
    for child_id, parent_ids in parents.items():
        child_role = roles.get(child_id)
        if child_role is None:
            raise ProjectAssignmentError("La jerarquía solo puede relacionar agentes asignados al proyecto.")
        allowed = ALLOWED_PARENT_ROLES.get(child_role)
        if not parent_ids:
            if child_role == TYPE_1_ROLE and not has_router:
                continue
            if allowed:
                raise ProjectAssignmentError(
                    "Si el proyecto tiene un router, los subagentes de tipo 1 deben depender de él; "
                    "los de tipo 2 deben depender de un tipo 1."
                )
            continue
        if allowed is None:
            raise ProjectAssignmentError("Este agente no puede tener agentes padre en el proyecto.")
        for parent_id in parent_ids:
            if parent_id not in roles:
                raise ProjectAssignmentError("El agente padre debe estar asignado al proyecto.")
            if roles[parent_id] not in allowed:
                raise ProjectAssignmentError("La relación entre agentes no respeta la jerarquía router, tipo 1, tipo 2.")


def require_reachable_from_router(
    router_id: UUID, agent_ids: set[UUID], parents: dict[UUID, list[UUID]],
) -> None:
    """Workflow agents must be the router or descend from it through the project hierarchy."""
    children: dict[UUID, set[UUID]] = {}
    for child_id, parent_ids in parents.items():
        for parent_id in parent_ids:
            children.setdefault(parent_id, set()).add(child_id)
    reachable = {router_id}
    frontier = [router_id]
    while frontier:
        for child_id in children.get(frontier.pop(), ()):
            if child_id not in reachable:
                reachable.add(child_id)
                frontier.append(child_id)
    if not agent_ids.issubset(reachable):
        raise ProjectAssignmentError("Los agentes del flujo deben ser alcanzables desde el router del flujo.")


def require_project_tools(
    selected: dict[str, list[str]], available: dict[str, list[str]],
) -> None:
    for server_id, tools in selected.items():
        if server_id not in available or not set(tools).issubset(available[server_id]):
            raise ProjectAssignmentError("El MCP y sus tools deben estar asignados primero al proyecto.")
