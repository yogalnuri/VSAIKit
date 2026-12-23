from urllib.parse import urlsplit

from app.domain.knowledge import EMBEDDING_MODEL

DEFAULT_RAG_BASE_URL = "http://localhost:8765"


class RagDefinitionError(ValueError):
    pass


def normalize_rag_base_url(value: str) -> str:
    candidate = value.strip().rstrip("/")
    try:
        parts = urlsplit(candidate)
        port = parts.port
    except ValueError as exc:
        raise RagDefinitionError("La URL del RAG no es válida.") from exc
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise RagDefinitionError("La URL del RAG debe ser http o https e incluir un host.")
    if parts.username or parts.password:
        raise RagDefinitionError("La URL del RAG no puede incluir credenciales; el token se configura en la extensión.")
    if parts.query or parts.fragment or port == 0:
        raise RagDefinitionError("La URL del RAG no puede incluir parámetros ni fragmentos.")
    return candidate


def normalize_rag_name(value: str) -> str:
    name = " ".join(value.split())
    if not name:
        raise RagDefinitionError("El nombre del RAG es obligatorio.")
    return name


__all__ = [
    "DEFAULT_RAG_BASE_URL",
    "EMBEDDING_MODEL",
    "RagDefinitionError",
    "normalize_rag_base_url",
    "normalize_rag_name",
]
