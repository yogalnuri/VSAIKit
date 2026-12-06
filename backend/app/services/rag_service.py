"""Compatibility adapter for existing RAG consumers.

New code should construct the application service through app.composition.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.application.knowledge import KnowledgeMatch
from app.composition import knowledge_service
from app.domain.errors import EmbeddingError as EmbeddingError
from app.infrastructure.knowledge import embed_texts as _embed_texts


class RAGService:
    def __init__(self, session: AsyncSession):
        self._service = knowledge_service(session, _embed_texts)

    async def ingest_document(
        self, source_name: str, content: str, chunk_size: int = 800, overlap: int = 100
    ) -> int:
        return await self._service.ingest_document(source_name, content, chunk_size, overlap)

    async def search_similar(self, query: str, top_k: int = 5) -> list[KnowledgeMatch]:
        return await self._service.search_similar(query, top_k)

    async def delete_source(self, source_name: str) -> int:
        return await self._service.delete_source(source_name)
