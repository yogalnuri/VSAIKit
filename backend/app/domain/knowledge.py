from dataclasses import dataclass
from uuid import UUID

EMBEDDING_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
EMBEDDING_DIMENSIONS = 384
LEGACY_EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"


@dataclass(frozen=True)
class KnowledgeScope:
    project_id: UUID | None = None
    agent_id: UUID | None = None

    def __post_init__(self) -> None:
        if self.agent_id is not None and self.project_id is None:
            raise ValueError("An agent knowledge scope requires a project")


class KnowledgeForbidden(Exception):
    pass


class KnowledgeNotFound(Exception):
    pass


def split_document(
    source_name: str, content: str, chunk_size: int, overlap: int
) -> list[str]:
    if not source_name.strip() or len(source_name) > 255:
        raise ValueError("Source name must contain 1 to 255 characters")
    if not content.strip():
        raise ValueError("Document content must not be empty")
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("Chunk size must be positive and overlap smaller than chunk size")

    chunks = []
    start = 0
    while start < len(content):
        end = min(start + chunk_size, len(content))
        chunks.append(content[start:end])
        if end == len(content):
            break
        start = end - overlap
    return chunks
