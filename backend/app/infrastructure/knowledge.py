"""PostgreSQL and FastEmbed implementations of the knowledge ports."""

import asyncio
import logging
import math
from collections.abc import Callable
from threading import Lock
from uuid import UUID, uuid4

from fastembed import TextEmbedding
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.knowledge import KnowledgeMatch, KnowledgeSource
from app.domain.errors import EmbeddingError
from app.domain.knowledge import EMBEDDING_DIMENSIONS, EMBEDDING_MODEL, KnowledgeScope
from app.models import KnowledgeChunk
from app.infrastructure.knowledge_publications import KnowledgePublicationStore

logger = logging.getLogger(__name__)
_embedding_model: TextEmbedding | None = None
_embedding_lock = Lock()


def embed_texts(texts: list[str], *, query: bool = False) -> list[list[float]]:
    global _embedding_model
    try:
        with _embedding_lock:
            if _embedding_model is None:
                _embedding_model = TextEmbedding(model_name=EMBEDDING_MODEL)
            vectors = _embedding_model.query_embed(texts) if query else _embedding_model.embed(texts)
            result = [vector.tolist() for vector in vectors]
        if len(result) != len(texts) or any(
            len(vector) != EMBEDDING_DIMENSIONS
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

    @staticmethod
    def _scope(scope: KnowledgeScope, *, shared: bool = False):
        project = KnowledgeChunk.project_id.is_(None) if scope.project_id is None else KnowledgeChunk.project_id == scope.project_id
        agent = KnowledgeChunk.agent_id.is_(None) if scope.agent_id is None else KnowledgeChunk.agent_id == scope.agent_id
        if shared:
            if scope.agent_id is None:
                return (project,)
            agent = or_(agent, KnowledgeChunk.agent_id.is_(None))
        return project, agent

    async def add_chunks(
        self, source_name: str, chunks: list[str], vectors: list[list[float]], scope: KnowledgeScope
    ) -> None:
        publications = KnowledgePublicationStore(self._session)
        state, documents = await publications.working(scope)
        documents = [item for item in documents if item["source_name"] != source_name]
        documents.extend([{
            "id": str(uuid4()), "source_name": source_name, "content": chunk,
            "metadata_json": {"chunk_index": index}, "embedding": vector, "embedding_model": EMBEDDING_MODEL,
            "project_id": str(scope.project_id) if scope.project_id else None,
            "agent_id": str(scope.agent_id) if scope.agent_id else None,
        } for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))])
        publications.stage(state, documents)

    async def search(self, vector: list[float], limit: int, scope: KnowledgeScope) -> list[KnowledgeMatch]:
        distance = KnowledgeChunk.embedding.cosine_distance(vector)
        result = await self._session.execute(
            select(KnowledgeChunk, distance.label("distance"))
            .where(*self._scope(scope, shared=True), KnowledgeChunk.embedding.is_not(None),
                   KnowledgeChunk.embedding_model == EMBEDDING_MODEL)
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
                "project_id": chunk.project_id, "agent_id": chunk.agent_id,
            }
            for chunk, distance_value in result
        ]

    async def delete_source(self, source_name: str, scope: KnowledgeScope) -> int:
        publications = KnowledgePublicationStore(self._session)
        state, documents = await publications.working(scope)
        remaining = [item for item in documents if item["source_name"] != source_name]
        count = len(documents) - len(remaining)
        if count:
            publications.stage(state, remaining)
        return count

    async def sources(self, scope: KnowledgeScope) -> list[KnowledgeSource]:
        publications = KnowledgePublicationStore(self._session)
        scopes = [scope]
        if scope.agent_id is not None:
            scopes.append(KnowledgeScope(scope.project_id))
        result = {}
        for item_scope in scopes:
            _, documents = await publications.working(item_scope)
            for document in documents:
                key = (document["source_name"], document["project_id"], document["agent_id"])
                item = result.setdefault(key, {
                    "source_name": key[0], "project_id": UUID(key[1]) if key[1] else None,
                    "agent_id": UUID(key[2]) if key[2] else None, "chunks": 0, "pending": 0,
                })
                item["chunks"] += 1
                item["pending"] += int(document["embedding"] is None or document["embedding_model"] != EMBEDDING_MODEL)
        return sorted(result.values(), key=lambda item: (item["source_name"], str(item["agent_id"])))

    async def active_sources(self, scope: KnowledgeScope) -> list[KnowledgeSource]:
        rows = (await self._session.execute(
            select(KnowledgeChunk.source_name, KnowledgeChunk.project_id, KnowledgeChunk.agent_id,
                   func.count().label("chunks"), func.count().filter(
                       or_(KnowledgeChunk.embedding_model != EMBEDDING_MODEL, KnowledgeChunk.embedding.is_(None))
                   ).label("pending"))
            .where(*self._scope(scope, shared=True))
            .group_by(KnowledgeChunk.source_name, KnowledgeChunk.project_id, KnowledgeChunk.agent_id)
            .order_by(KnowledgeChunk.source_name, KnowledgeChunk.agent_id)
        )).all()
        return [{"source_name": row.source_name, "project_id": row.project_id, "agent_id": row.agent_id,
                 "chunks": row.chunks, "pending": row.pending} for row in rows]

    async def pending_chunks(self, source_name: str, scope: KnowledgeScope) -> list[tuple[UUID, str]]:
        rows = (await self._session.execute(
            select(KnowledgeChunk.id, KnowledgeChunk.content)
            .where(KnowledgeChunk.source_name == source_name, *self._scope(scope),
                   or_(KnowledgeChunk.embedding_model != EMBEDDING_MODEL, KnowledgeChunk.embedding.is_(None)))
            .order_by(KnowledgeChunk.id).with_for_update()
        )).all()
        return [(row.id, row.content) for row in rows]

    async def replace_vectors(self, ids: list[UUID], vectors: list[list[float]]) -> None:
        for item_id, vector in zip(ids, vectors, strict=True):
            await self._session.execute(update(KnowledgeChunk).where(KnowledgeChunk.id == item_id)
                                        .values(embedding=vector, embedding_model=EMBEDDING_MODEL))

    async def assign_source(self, source_name: str, scope: KnowledgeScope) -> int:
        publications = KnowledgePublicationStore(self._session)
        source_state, source_docs = await publications.working(KnowledgeScope())
        moved = [item for item in source_docs if item["source_name"] == source_name]
        if not moved:
            return 0
        target_state, target_docs = await publications.working(scope)
        for item in moved:
            item = dict(item)
            item.update(id=str(uuid4()), project_id=str(scope.project_id),
                        agent_id=str(scope.agent_id) if scope.agent_id else None)
            target_docs.append(item)
        publications.stage(source_state, [item for item in source_docs if item["source_name"] != source_name])
        publications.stage(target_state, target_docs)
        return len(moved)

    async def commit(self) -> None:
        await self._session.commit()
