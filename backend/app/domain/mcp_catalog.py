from dataclasses import dataclass
from typing import Any, AsyncIterator, Protocol


class MCPRegistryError(Exception):
    pass


@dataclass(frozen=True)
class MCPRegistryEntry:
    name: str
    title: str
    description: str
    version: str
    packages: list[dict[str, Any]]
    remotes: list[dict[str, Any]]
    metadata: dict[str, Any]
    available: bool


class MCPRegistryReader(Protocol):
    def pages(self) -> AsyncIterator[dict[str, Any]]: ...


def registry_objects(value: Any) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise MCPRegistryError("El registro MCP debe devolver listas de objetos.")
    return value


def validate_transport(value: Any) -> None:
    if not isinstance(value, dict) or not isinstance(value.get("type"), str):
        raise MCPRegistryError("Transporte del registro MCP inválido.")
    if value.get("url") is not None and not isinstance(value["url"], str):
        raise MCPRegistryError("URL del registro MCP inválida.")
    for header in registry_objects(value.get("headers")):
        if not isinstance(header.get("name"), str):
            raise MCPRegistryError("Cabecera del registro MCP inválida.")


def registry_entries(pages: list[dict[str, Any]]) -> list[MCPRegistryEntry]:
    entries = []
    names: set[str] = set()
    for page in pages:
        for item in registry_objects(page.get("servers")):
            server = item.get("server")
            metadata = item.get("_meta")
            if not isinstance(metadata, dict):
                raise MCPRegistryError("Metadatos del registro MCP inválidos.")
            official = metadata.get("io.modelcontextprotocol.registry/official", {})
            if not isinstance(server, dict) or not isinstance(official, dict):
                raise MCPRegistryError("Registro MCP inválido.")
            for key, limit in (("name", 200), ("description", 4000), ("version", 255)):
                value = server.get(key)
                if not isinstance(value, str) or not value.strip() or len(value) > limit:
                    raise MCPRegistryError(f"Campo MCP inválido: {key}.")
            name = server["name"]
            if name in names:
                raise MCPRegistryError("El registro MCP contiene nombres repetidos.")
            names.add(name)
            title = server.get("title") or name
            if not isinstance(title, str) or len(title) > 1024:
                raise MCPRegistryError("Título MCP inválido.")
            if official.get("status") not in ("active", "deprecated", "deleted"):
                raise MCPRegistryError("Estado del registro MCP inválido.")
            packages = registry_objects(server.get("packages"))
            remotes = registry_objects(server.get("remotes"))
            for package in packages:
                if any(not isinstance(package.get(key), str) or not package[key] for key in ("registryType", "identifier")):
                    raise MCPRegistryError("Paquete del registro MCP inválido.")
                if package.get("version") is not None and not isinstance(package["version"], str):
                    raise MCPRegistryError("Versión del paquete MCP inválida.")
                validate_transport(package.get("transport"))
                for variable in registry_objects(package.get("environmentVariables")):
                    if not isinstance(variable.get("name"), str):
                        raise MCPRegistryError("Variable del paquete MCP inválida.")
            for remote in remotes:
                validate_transport(remote)
            entries.append(MCPRegistryEntry(
                name, title, server["description"], server["version"],
                packages, remotes,
                item, official["status"] == "active",
            ))
    return entries
