from urllib.parse import urlsplit

from app.domain.rag import RagDefinitionError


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
