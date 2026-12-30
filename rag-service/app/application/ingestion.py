"""Use cases for ingesting, re-embedding and searching documents. Depend only on ports."""

from app.application.activity import ActivityLog, NullActivityLog
from app.application.ports import Chunk, ChunkStore, Embedder, Hit, SourceSummary
from app.domain.documents import check_source_name, chunk_text


class EmptyDocument(ValueError):
    """The document has no text to index."""


class IngestDocument:
    def __init__(self, store: ChunkStore, embedder: Embedder, activity: ActivityLog | None = None):
        self._store = store
        self._embedder = embedder
        self._activity = activity or NullActivityLog()

    def __call__(self, source_name: str, content: str) -> int:
        name = check_source_name(source_name)
        pieces = chunk_text(content)
        if not pieces:
            raise EmptyDocument("El documento no tiene texto.")
        chunks = [Chunk(name, index, piece) for index, piece in enumerate(pieces)]
        vectors = self._embedder.embed_passages(pieces)
        self._store.replace_source(name, chunks, vectors, self._embedder.model_name)
        self._activity.record("ingest", f"{len(chunks)} fragmentos", name)
        return len(chunks)


class ReindexAll:
    """Re-embeds every stored chunk, e.g. after the embedding model changed."""

    def __init__(self, store: ChunkStore, embedder: Embedder, activity: ActivityLog | None = None):
        self._store = store
        self._embedder = embedder
        self._activity = activity or NullActivityLog()

    def __call__(self) -> int:
        count = 0
        for source in self._store.sources():
            chunks = self._store.load_source(source)
            vectors = self._embedder.embed_passages([c.content for c in chunks])
            self._store.replace_source(source, chunks, vectors, self._embedder.model_name)
            count += 1
        self._activity.record("reindex", f"{count} documentos con {self._embedder.model_name}")
        return count


def needs_reindex(store: ChunkStore, embedder: Embedder) -> bool:
    models = store.embedding_models()
    return bool(models) and models != {embedder.model_name}


class SourceNotFound(LookupError):
    """No stored chunks for the requested source."""


class ListSources:
    def __init__(self, store: ChunkStore):
        self._store = store

    def __call__(self) -> list[SourceSummary]:
        return self._store.summaries()


class ReadSource:
    def __init__(self, store: ChunkStore):
        self._store = store

    def __call__(self, source_name: str) -> list[Chunk]:
        chunks = self._store.load_source(source_name)
        if not chunks:
            raise SourceNotFound(source_name)
        return chunks


class SearchDocuments:
    def __init__(self, store: ChunkStore, embedder: Embedder, activity: ActivityLog | None = None):
        self._store = store
        self._embedder = embedder
        self._activity = activity or NullActivityLog()

    def __call__(self, query: str, limit: int) -> list[Hit]:
        hits = self._store.search(self._embedder.embed_query(query), limit)
        # The query text is not logged: it may contain sensitive project content.
        self._activity.record("search", f"{len(hits)} resultados (límite {limit})")
        return hits


class RagStats:
    def __init__(self, store: ChunkStore, embedder: Embedder):
        self._store = store
        self._embedder = embedder

    def __call__(self) -> dict[str, int | str]:
        summaries = self._store.summaries()
        return {
            "documents": len(summaries),
            "chunks": sum(s.chunks for s in summaries),
            "embedding_model": self._embedder.model_name,
            "dimensions": self._embedder.dimensions,
        }
