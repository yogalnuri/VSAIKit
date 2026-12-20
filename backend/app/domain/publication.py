"""Framework-independent publication invariants and read sanitization."""

from copy import deepcopy
from typing import Any


class PublicationConflict(Exception):
    pass


class NoPublicationDraft(Exception):
    pass


def check_revision(actual: int | None, expected: int | None) -> None:
    if expected is not None and (actual if actual is not None else 0) != expected:
        raise PublicationConflict("Draft changed; reload before saving or publishing")


def sanitize_snapshot(kind: str, snapshot: dict[str, Any] | None) -> dict[str, Any] | None:
    if snapshot is None:
        return None
    result = deepcopy(snapshot)
    if kind == "mcp-servers":
        secrets = [
            value for key in ("env_vars_json", "headers_json")
            for value in result.get(key, {}).values() if value
        ]
        for key in ("env_vars_json", "headers_json"):
            result[key] = {name: "********" for name in result.get(key, {})}
        # Un servidor puede repetir sus secretos en argumentos o metadatos.
        def redact(value: Any) -> Any:
            if isinstance(value, str):
                for secret in secrets:
                    value = value.replace(secret, "********")
                return value
            if isinstance(value, list):
                return [redact(item) for item in value]
            if isinstance(value, dict):
                return {redact(key): redact(item) for key, item in value.items()}
            return value
        result = redact(result)
    if kind == "knowledge":
        for document in result.get("documents", []):
            document.pop("embedding", None)
    return result
