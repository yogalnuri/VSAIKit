from dataclasses import dataclass
from typing import Protocol

from app.domain.access import RagPrincipal


class TokenVerifier(Protocol):
    """Turns a bearer token into a principal scoped to this RAG and project."""

    def verify(self, token: str) -> RagPrincipal: ...


DOCUMENT_KIND = "document"
CONVERSATION_KIND = "conversation"


@dataclass(frozen=True)
class Chunk:
    source_name: str
    chunk_index: int
    content: str
    kind: str = DOCUMENT_KIND
    author_id: str | None = None
    agent_name: str | None = None


@dataclass(frozen=True)
class SourceSummary:
    source_name: str
    chunks: int


@dataclass(frozen=True)
class Hit:
    source_name: str
    chunk_index: int
    content: str
    score: float
    kind: str = DOCUMENT_KIND
    author_id: str | None = None
    agent_name: str | None = None


@dataclass(frozen=True)
class StoredVector:
    source_name: str
    chunk_index: int
    vector: list[float]


class Embedder(Protocol):
    model_name: str
    dimensions: int

    def warmup(self) -> None: ...

    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class ChunkStore(Protocol):
    def ensure_schema(self, dimensions: int) -> None: ...

    def replace_source(
        self, source_name: str, chunks: list[Chunk], vectors: list[list[float]], model_name: str,
    ) -> None: ...

    def sources(self) -> list[str]: ...

    def search(self, vector: list[float], limit: int) -> list[Hit]: ...

    def stored_vectors(self, limit: int) -> list[StoredVector]: ...

    def summaries(self) -> list[SourceSummary]: ...

    def load_source(self, source_name: str) -> list[Chunk]: ...

    def embedding_models(self) -> set[str]: ...

    def search(self, vector: list[float], limit: int) -> list[Hit]: ...

    def stored_vectors(self, limit: int) -> list[StoredVector]: ...
