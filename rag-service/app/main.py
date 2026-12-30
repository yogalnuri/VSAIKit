"""Composition root: wires settings, adapters, use cases and the HTTP router."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.application.ingestion import (
    IngestDocument, ListSources, RagStats, ReadSource, ReindexAll, SearchDocuments, needs_reindex,
)
from app.application.ports import ChunkStore, Embedder
from app.infrastructure.jwt_token_verifier import JwtTokenVerifier
from app.infrastructure.memory_activity import MemoryActivityLog
from app.infrastructure.pgvector_store import PgVectorStore
from app.infrastructure.sentence_embedder import SentenceTransformerEmbedder
from app.infrastructure.settings import Settings
from app.presentation.api import WEB_DIR, router


def create_app(
    settings: Settings | None = None,
    *,
    embedder: Embedder | None = None,
    store: ChunkStore | None = None,
) -> FastAPI:
    settings = settings or Settings()
    embedder = embedder or SentenceTransformerEmbedder(
        model_name=settings.EMBEDDING_MODEL,
        dimensions=settings.EMBEDDING_DIMENSIONS,
        device=settings.EMBEDDING_DEVICE,
        passage_prefix=settings.EMBEDDING_PASSAGE_PREFIX,
        query_prefix=settings.EMBEDDING_QUERY_PREFIX,
    )
    store = store or PgVectorStore(settings.DATABASE_URL)
    activity = MemoryActivityLog()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        embedder.warmup()
        store.ensure_schema(embedder.dimensions)
        if needs_reindex(store, embedder):
            ReindexAll(store, embedder, activity)()
        app.state.model_ready = True
        yield

    app = FastAPI(title="Argos RAG", version="0.1.0", lifespan=lifespan)
    app.state.model_ready = False
    app.state.token_verifier = JwtTokenVerifier(
        public_key=settings.TOKEN_PUBLIC_KEY,
        rag_id=settings.ID,
        project_id=settings.PROJECT_ID,
    )
    app.state.ingest = IngestDocument(store, embedder, activity)
    app.state.search = SearchDocuments(store, embedder, activity)
    app.state.reindex = ReindexAll(store, embedder, activity)
    app.state.list_sources = ListSources(store)
    app.state.read_source = ReadSource(store)
    app.state.stats = RagStats(store, embedder)
    app.state.recent_activity = activity.recent
    app.include_router(router)
    app.mount("/web", StaticFiles(directory=WEB_DIR), name="web")
    return app
