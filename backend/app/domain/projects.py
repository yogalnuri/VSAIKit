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


def require_project_tools(
    selected: dict[str, list[str]], available: dict[str, list[str]],
) -> None:
    for server_id, tools in selected.items():
        if server_id not in available or not set(tools).issubset(available[server_id]):
            raise ProjectAssignmentError("El MCP y sus tools deben estar asignados primero al proyecto.")
