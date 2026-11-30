import logging
import math
from threading import Lock

from fastembed import TextEmbedding
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.models import KnowledgeChunk

logger = logging.getLogger(__name__)
_embedding_model: TextEmbedding | None = None
_embedding_lock = Lock()


class EmbeddingError(Exception):
    pass


def _embed_texts(texts: list[str], *, query: bool = False) -> list[list[float]]:
    global _embedding_model
    try:
        with _embedding_lock:
            if _embedding_model is None:
                _embedding_model = TextEmbedding(model_name="BAAI/bge-small-en-v1.5")
            vectors = (
                _embedding_model.query_embed(texts)
                if query
                else _embedding_model.embed(texts)
            )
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


class RAGService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def ingest_document(
        self, source_name: str, content: str, chunk_size: int = 800, overlap: int = 100
    ) -> int:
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

        vectors = await run_in_threadpool(_embed_texts, chunks)
        self.session.add_all(
            [
                KnowledgeChunk(
                    source_name=source_name,
                    content=chunk,
                    metadata_json={"chunk_index": index},
                    embedding=vector,
                )
                for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
            ]
        )
        await self.session.commit()
        return len(chunks)

    async def search_similar(self, query: str, top_k: int = 5) -> list[dict]:
        if not query.strip() or not 1 <= top_k <= 100:
            raise ValueError("Query must not be empty and top_k must be between 1 and 100")
        vector = (await run_in_threadpool(_embed_texts, [query], query=True))[0]
        distance = KnowledgeChunk.embedding.cosine_distance(vector)
        result = await self.session.execute(
            select(KnowledgeChunk, distance.label("distance"))
            .where(KnowledgeChunk.embedding.is_not(None))
            .order_by(distance, KnowledgeChunk.id)
            .limit(top_k)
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
        result = await self.session.execute(
            delete(KnowledgeChunk)
            .where(KnowledgeChunk.source_name == source_name)
            .returning(KnowledgeChunk.id)
        )
        count = len(result.all())
        await self.session.commit()
        return count
