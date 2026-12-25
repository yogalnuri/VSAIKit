from app.domain.knowledge import EMBEDDING_MODEL

DEFAULT_RAG_BASE_URL = "http://localhost:8765"


class RagDefinitionError(ValueError):
    pass


def normalize_rag_name(value: str) -> str:
    name = " ".join(value.split())
    if not name:
        raise RagDefinitionError("El nombre del RAG es obligatorio.")
    return name


__all__ = [
    "DEFAULT_RAG_BASE_URL",
    "EMBEDDING_MODEL",
    "RagDefinitionError",
    "normalize_rag_name",
]
