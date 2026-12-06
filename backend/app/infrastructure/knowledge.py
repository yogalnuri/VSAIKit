"""PostgreSQL and FastEmbed implementations of the knowledge ports."""

import asyncio
import logging
import math
from collections.abc import Callable
from threading import Lock

from fastembed import TextEmbedding
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.knowledge import KnowledgeMatch
from app.domain.errors import EmbeddingError
from app.models import KnowledgeChunk

logger = logging.getLogger(__name__)
_embedding_model: TextEmbedding | None = None
_embedding_lock = Lock()


def embed_texts(texts: list[str], *, query: bool = False) -> list[list[float]]:
    global _embedding_model
    try:
        with _embedding_lock:
            if _embedding_model is None:
                _embedding_model = TextEmbedding(model_name="BAAI/bge-small-en-v1.5")
            vectors = _embedding_model.query_embed(texts) if query else _embedding_model.embed(texts)
            result = [vector.tolist() for vector in vectors]
        if len(result) != len(texts) or any(
            len(vector) != 384
            or not all(math.isfinite(value) for value in vector)
            or not any(vector)
            for vector in result
        ):
            raise ValueError("Invalid embedding returned by model")
        return result
    except (OSError, RuntimeError, ValueError) as exc:
        logger.exception("Failed to generate knowledge embeddings")
        raise EmbeddingError("Embedding model unavailable or returned invalid vectors") from exc


class FastEmbedAdapter:
    def __init__(self, embedder: Callable[..., list[list[float]]] = embed_texts):
        self._embedder = embedder

    async def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        return await asyncio.to_thread(self._embedder, texts, query=query)


class SqlAlchemyKnowledgeRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def add_chunks(
        self, source_name: str, chunks: list[str], vectors: list[list[float]]
    ) -> None:
        self._session.add_all([
            KnowledgeChunk(
                source_name=source_name,
                content=chunk,
                metadata_json={"chunk_index": index},
                embedding=vector,
            )
            for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
        ])

    async def search(self, vector: list[float], limit: int) -> list[KnowledgeMatch]:
        distance = KnowledgeChunk.embedding.cosine_distance(vector)
        result = await self._session.execute(
            select(KnowledgeChunk, distance.label("distance"))
            .where(KnowledgeChunk.embedding.is_not(None))
            .order_by(distance, KnowledgeChunk.id)
            .limit(limit)
        )
        return [
            {
                "id": chunk.id,
                "source_name": chunk.source_name,
                "content": chunk.content,
                "metadata_json": chunk.metadata_json,
                "score": 1.0 - float(distance_value),
            }
            for chunk, distance_value in result
        ]

    async def delete_source(self, source_name: str) -> int:
        result = await self._session.execute(
            delete(KnowledgeChunk)
            .where(KnowledgeChunk.source_name == source_name)
            .returning(KnowledgeChunk.id)
        )
        return len(result.all())

    async def commit(self) -> None:
        await self._session.commit()
