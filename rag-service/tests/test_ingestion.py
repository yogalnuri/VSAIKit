"""Tests for chunking, ingestion, search, reindexing and the document endpoints (fakes, no GPU/DB)."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from app.application.ingestion import IngestDocument, ReindexAll, needs_reindex
from app.application.ports import Chunk, Hit, SourceSummary
from app.domain.documents import UnsupportedDocument, chunk_text
from app.infrastructure.settings import Settings
from app.main import create_app

RAG_ID = str(uuid4())
PROJECT_ID = str(uuid4())
PRIVATE_KEY = Ed25519PrivateKey.generate()
PUBLIC_PEM = PRIVATE_KEY.public_key().public_bytes(
    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
).decode()


class FakeEmbedder:
    def __init__(self, model_name="model-a"):
        self.model_name = model_name
        self.dimensions = 3

    def warmup(self):
        pass

    def _vector(self, text):
        return [float(len(text)), float(text.count("a")), 1.0]

    def embed_passages(self, texts):
        return [self._vector(t) for t in texts]

    def embed_query(self, text):
        return self._vector(text)


class FakeStore:
    def __init__(self):
        self.data: dict[str, tuple[list[Chunk], list[list[float]], str]] = {}

    def ensure_schema(self, dimensions):
        pass

    def replace_source(self, source_name, chunks, vectors, model_name):
        self.data[source_name] = (list(chunks), list(vectors), model_name)

    def sources(self):
        return sorted(self.data)

    def summaries(self):
        return [SourceSummary(name, len(chunks)) for name, (chunks, _, _) in sorted(self.data.items())]

    def load_source(self, source_name):
        return list(self.data.get(source_name, ([],))[0])

    def embedding_models(self):
        return {model for _, _, model in self.data.values()}

    def search(self, vector, limit):
        hits = [
            Hit(c.source_name, c.chunk_index, c.content, 1.0)
            for chunks, _, _ in self.data.values() for c in chunks
        ]
        return hits[:limit]


def make_token(scope="read") -> str:
    now = datetime.now(timezone.utc)
    claims = {
        "iss": "argos-backend", "aud": RAG_ID, "sub": str(uuid4()), "project_id": PROJECT_ID,
        "scope": scope, "iat": now, "exp": now + timedelta(minutes=15), "jti": str(uuid4()),
    }
    return jwt.encode(claims, PRIVATE_KEY, algorithm="EdDSA", headers={"kid": "argos-rag-1"})


def make_client() -> TestClient:
    settings = Settings(ID=RAG_ID, PROJECT_ID=PROJECT_ID, TOKEN_PUBLIC_KEY=PUBLIC_PEM)
    return TestClient(create_app(settings, embedder=FakeEmbedder(), store=FakeStore()))


def test_chunking_keeps_short_paragraphs_together_and_splits_long_ones() -> None:
    short = chunk_text("uno\n\ndos", max_chars=50, overlap=5)
    assert short == ["uno\n\ndos"]
    long_text = "x" * 250
    pieces = chunk_text(long_text, max_chars=100, overlap=20)
    assert all(len(p) <= 100 for p in pieces)
    assert pieces[0][-20:] == pieces[1][:20]


def test_only_markdown_and_text_documents_are_ingested() -> None:
    with pytest.raises(UnsupportedDocument):
        IngestDocument(FakeStore(), FakeEmbedder())("manual.pdf", "contenido")


def test_ingest_stores_chunks_with_embedding_model() -> None:
    store = FakeStore()
    count = IngestDocument(store, FakeEmbedder("model-a"))("guia.md", "primer parrafo\n\nsegundo parrafo")
    assert count == 1
    assert store.embedding_models() == {"model-a"}


def test_reindex_is_needed_only_when_stored_model_differs() -> None:
    store = FakeStore()
    IngestDocument(store, FakeEmbedder("model-a"))("a.txt", "texto")
    assert needs_reindex(store, FakeEmbedder("model-b"))
    assert not needs_reindex(store, FakeEmbedder("model-a"))
    assert ReindexAll(store, FakeEmbedder("model-b"))() == 1
    assert store.embedding_models() == {"model-b"}


def test_document_endpoint_requires_write_token() -> None:
    with make_client() as client:
        body = {"source_name": "a.md", "content": "hola"}
        assert client.post("/v1/documents", json=body).status_code == 401
        read = {"Authorization": f"Bearer {make_token('read')}"}
        assert client.post("/v1/documents", json=body, headers=read).status_code == 401
        write = {"Authorization": f"Bearer {make_token('write')}"}
        assert client.post("/v1/documents", json=body, headers=write).status_code == 201


def test_unsupported_document_returns_422() -> None:
    with make_client() as client:
        headers = {"Authorization": f"Bearer {make_token('write')}"}
        response = client.post("/v1/documents", json={"source_name": "a.pdf", "content": "x"}, headers=headers)
        assert response.status_code == 422


def test_search_returns_ingested_chunks() -> None:
    with make_client() as client:
        headers = {"Authorization": f"Bearer {make_token('write')}"}
        client.post("/v1/documents", json={"source_name": "a.md", "content": "hola"}, headers=headers)
        response = client.post(
            "/v1/search", json={"query": "hola", "limit": 3},
            headers={"Authorization": f"Bearer {make_token('read')}"},
        )
        assert response.status_code == 200
        assert response.json()["results"][0]["source_name"] == "a.md"


def test_console_lists_and_reads_documents_with_read_token() -> None:
    with make_client() as client:
        write = {"Authorization": f"Bearer {make_token('write')}"}
        client.post("/v1/documents", json={"source_name": "a.md", "content": "hola"}, headers=write)
        read = {"Authorization": f"Bearer {make_token('read')}"}
        listed = client.get("/v1/sources", headers=read).json()["sources"]
        assert listed == [{"source_name": "a.md", "chunks": 1}]
        doc = client.get("/v1/sources/a.md", headers=read).json()
        assert doc["chunks"][0]["content"] == "hola"
        assert client.get("/v1/sources/nope.md", headers=read).status_code == 404
        assert client.get("/v1/sources").status_code == 401
        page = client.get("/")
        assert page.status_code == 200 and "Argos RAG" in page.text


def test_activity_and_stats_are_readable_and_never_store_query_text() -> None:
    with make_client() as client:
        write = {"Authorization": f"Bearer {make_token('write')}"}
        read = {"Authorization": f"Bearer {make_token('read')}"}
        client.post("/v1/documents", json={"source_name": "a.md", "content": "hola"}, headers=write)
        client.post("/v1/search", json={"query": "secreto-de-proyecto", "limit": 3}, headers=read)

        stats = client.get("/v1/stats", headers=read).json()
        assert stats == {"documents": 1, "chunks": 1, "embedding_model": "model-a", "dimensions": 3}

        events = client.get("/v1/activity", headers=read).json()["events"]
        assert [e["action"] for e in events] == ["search", "ingest"]
        assert events[1]["source_name"] == "a.md"
        assert "secreto-de-proyecto" not in str(events)
        assert client.get("/v1/activity").status_code == 401
