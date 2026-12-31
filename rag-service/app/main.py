"""Composition root: wires settings, adapters, use cases and the HTTP router."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.application.ingestion import (
    IngestDocument, ListSources, RagStats, ReadSource, ReindexAll, SearchDocuments, needs_reindex,
)
from app.application.console_access import ConsolePasswordLogin, ConsoleSsoLogin
from app.application.knowledge_map import BuildKnowledgeMap
from app.application.conversations import ConversationStore, ListConversationTurns, RecordConversationTurn
from app.application.ports import ChunkStore, Embedder
from app.infrastructure.backend_identity_gateway import BackendIdentityGateway
from app.infrastructure.jwt_token_verifier import JwtTokenVerifier
from app.infrastructure.memory_activity import MemoryActivityLog
from app.infrastructure.pca_projector import PcaProjector
from app.infrastructure.pgvector_store import PgConversationStore, PgVectorStore
from app.infrastructure.sentence_embedder import SentenceTransformerEmbedder
from app.infrastructure.settings import Settings
from app.presentation.api import WEB_DIR, router


def create_app(
    settings: Settings | None = None,
    *,
    embedder: Embedder | None = None,
    store: ChunkStore | None = None,
    conversation_store: ConversationStore | None = None,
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
    conversations = conversation_store or PgConversationStore(settings.DATABASE_URL)
    activity = MemoryActivityLog()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        embedder.warmup()
        store.ensure_schema(embedder.dimensions)
        conversations.ensure_schema()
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
    app.state.console_sso = ConsoleSsoLogin(
        BackendIdentityGateway(settings.BACKEND_URL), app.state.token_verifier,
        callback_uri=f"{settings.PUBLIC_URL.rstrip('/')}/v1/console/sso/callback",
    )
    app.state.console_password = ConsolePasswordLogin(
        BackendIdentityGateway(settings.BACKEND_URL), app.state.token_verifier,
    )
    app.state.console_cookie_secure = settings.CONSOLE_COOKIE_SECURE
    app.state.ingest = IngestDocument(store, embedder, activity)
    app.state.search = SearchDocuments(store, embedder, activity)
    app.state.reindex = ReindexAll(store, embedder, activity)
    app.state.list_sources = ListSources(store)
    app.state.read_source = ReadSource(store)
    app.state.stats = RagStats(store, embedder)
    app.state.knowledge_map = lambda: BuildKnowledgeMap(store, PcaProjector())()
    app.state.record_turn = RecordConversationTurn(conversations, store, embedder)
    app.state.list_turns = ListConversationTurns(conversations)
    app.state.recent_activity = activity.recent
    app.include_router(router)
    app.mount("/web", StaticFiles(directory=WEB_DIR), name="web")
    return app
