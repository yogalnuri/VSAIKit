"""Compatibility adapter for existing RAG consumers.

New code should construct the application service through app.composition.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.application.knowledge import CheckAccess, KnowledgeMatch, KnowledgeSource
from app.domain.knowledge import KnowledgeScope
from app.composition import knowledge_service
from app.domain.errors import EmbeddingError as EmbeddingError
from app.infrastructure.knowledge import embed_texts as _embed_texts


class RAGService:
    def __init__(self, session: AsyncSession):
        self._service = knowledge_service(session, _embed_texts)

    async def ingest_document(
        self, source_name: str, content: str, chunk_size: int = 800, overlap: int = 100,
        *, scope: KnowledgeScope = KnowledgeScope(), authorize: CheckAccess | None = None,
    ) -> int:
        return await self._service.ingest_document(source_name, content, chunk_size, overlap, scope=scope, authorize=authorize)

    async def search_similar(self, query: str, top_k: int = 5, *, scope: KnowledgeScope = KnowledgeScope(),
                             authorize: CheckAccess | None = None) -> list[KnowledgeMatch]:
        return await self._service.search_similar(query, top_k, scope=scope, authorize=authorize)

    async def delete_source(self, source_name: str, *, scope: KnowledgeScope = KnowledgeScope(),
                            authorize: CheckAccess | None = None) -> int:
        return await self._service.delete_source(source_name, scope=scope, authorize=authorize)

    async def sources(self, scope: KnowledgeScope, authorize: CheckAccess) -> list[KnowledgeSource]:
        return await self._service.sources(scope, authorize)

    async def reindex(self, source_name: str, scope: KnowledgeScope, authorize: CheckAccess) -> int:
        return await self._service.reindex(source_name, scope, authorize)

    async def assign_source(self, source_name: str, scope: KnowledgeScope,
                            global_access: CheckAccess, project_access: CheckAccess) -> int:
        return await self._service.assign_source(source_name, scope, global_access, project_access)
