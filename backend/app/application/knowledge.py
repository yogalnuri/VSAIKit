"""Knowledge use cases and the ports required by them."""

from typing import Any, Protocol, TypedDict
from uuid import UUID

from app.domain.errors import EmbeddingError
from app.domain.knowledge import split_document


class KnowledgeMatch(TypedDict):
    id: UUID
    source_name: str
    content: str
    metadata_json: dict[str, Any]
    score: float


class Embeddings(Protocol):
    async def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        """Return one vector per text, in input order."""
        ...


class KnowledgeRepository(Protocol):
    async def add_chunks(
        self, source_name: str, chunks: list[str], vectors: list[list[float]]
    ) -> None:
        """Stage a complete document for persistence."""
        ...

    async def search(self, vector: list[float], limit: int) -> list[KnowledgeMatch]:
        """Return nearest chunks, ordered by distance and then identifier."""
        ...

    async def delete_source(self, source_name: str) -> int:
        """Stage removal of all chunks in a source and return their count."""
        ...

    async def commit(self) -> None:
        """Commit staged changes."""
        ...


class KnowledgeService:
    def __init__(self, repository: KnowledgeRepository, embeddings: Embeddings):
        self._repository = repository
        self._embeddings = embeddings

    async def ingest_document(
        self, source_name: str, content: str, chunk_size: int = 800, overlap: int = 100
    ) -> int:
        chunks = split_document(source_name, content, chunk_size, overlap)
        vectors = await self._embeddings.embed(chunks)
        if len(vectors) != len(chunks):
            raise EmbeddingError("Embedding provider returned an incorrect number of vectors")
        await self._repository.add_chunks(source_name, chunks, vectors)
        await self._repository.commit()
        return len(chunks)

    async def search_similar(self, query: str, top_k: int = 5) -> list[KnowledgeMatch]:
        if not query.strip() or not 1 <= top_k <= 100:
            raise ValueError("Query must not be empty and top_k must be between 1 and 100")
        vectors = await self._embeddings.embed([query], query=True)
        if len(vectors) != 1:
            raise EmbeddingError("Embedding provider returned an incorrect number of vectors")
        return await self._repository.search(vectors[0], top_k)

    async def delete_source(self, source_name: str) -> int:
        count = await self._repository.delete_source(source_name)
        await self._repository.commit()
        return count
