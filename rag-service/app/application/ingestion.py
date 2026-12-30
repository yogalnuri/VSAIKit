"""Use cases for ingesting, re-embedding and searching documents. Depend only on ports."""

from app.application.ports import Chunk, ChunkStore, Embedder, Hit, SourceSummary
from app.domain.documents import check_source_name, chunk_text


class EmptyDocument(ValueError):
    """The document has no text to index."""


class IngestDocument:
    def __init__(self, store: ChunkStore, embedder: Embedder):
        self._store = store
        self._embedder = embedder

    def __call__(self, source_name: str, content: str) -> int:
        name = check_source_name(source_name)
        pieces = chunk_text(content)
        if not pieces:
            raise EmptyDocument("El documento no tiene texto.")
        chunks = [Chunk(name, index, piece) for index, piece in enumerate(pieces)]
        vectors = self._embedder.embed_passages(pieces)
        self._store.replace_source(name, chunks, vectors, self._embedder.model_name)
        return len(chunks)


class ReindexAll:
    """Re-embeds every stored chunk, e.g. after the embedding model changed."""

    def __init__(self, store: ChunkStore, embedder: Embedder):
        self._store = store
        self._embedder = embedder

    def __call__(self) -> int:
        count = 0
        for source in self._store.sources():
            chunks = self._store.load_source(source)
            vectors = self._embedder.embed_passages([c.content for c in chunks])
            self._store.replace_source(source, chunks, vectors, self._embedder.model_name)
            count += 1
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
    def __init__(self, store: ChunkStore, embedder: Embedder):
        self._store = store
        self._embedder = embedder

    def __call__(self, query: str, limit: int) -> list[Hit]:
        return self._store.search(self._embedder.embed_query(query), limit)
