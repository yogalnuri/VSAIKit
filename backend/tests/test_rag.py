import os

import pytest
from sqlalchemy import func, select

from app.domain.knowledge import KnowledgeScope
from app.infrastructure.knowledge_publications import KnowledgePublicationStore
from app.models import KnowledgeChunk
from app.services.rag_service import EmbeddingError, RAGService
from tests.test_phase1 import login, phase_client

pytestmark = pytest.mark.asyncio


def fake_embeddings(texts, *, query=False):
    return [
        ([1.0, 0.0] if "postgres" in text.lower() else [0.0, 1.0]) + [0.0] * 382
        for text in texts
    ]


async def publish_knowledge(session):
    # Ingested chunks are staged as a draft and only become searchable once published.
    state = await KnowledgePublicationStore(session).state(KnowledgeScope())
    await KnowledgePublicationStore(session).publish(KnowledgeScope(), state.draft_revision)
    await session.commit()


async def test_ingest_search_and_delete(phase_client, monkeypatch):
    client, session = phase_client
    monkeypatch.setattr("app.services.rag_service._embed_texts", fake_embeddings)
    assert (await client.get("/api/v1/knowledge/search", params={"q": "postgres"})).status_code == 401
    assert (await client.post("/api/v1/knowledge/ingest", json={})).status_code == 401
    assert (await client.delete("/api/v1/knowledge/architecture.md")).status_code == 401
    headers = await login(client)

    upload = await client.post(
        "/api/v1/knowledge/ingest",
        headers=headers,
        files={"file": ("architecture.md", b"# Architecture\nPostgres stores vectors.", "text/markdown")},
    )
    assert upload.status_code == 201
    assert upload.json() == {"source_name": "architecture.md", "chunks_created": 1}
    text = await client.post(
        "/api/v1/knowledge/ingest",
        headers=headers,
        json={"source_name": "other.txt", "content": "The user interface renders the page."},
    )
    assert text.status_code == 201
    await publish_knowledge(session)
    response = await client.get(
        "/api/v1/knowledge/search", headers=headers, params={"q": "postgres", "top_k": 2}
    )
    assert response.status_code == 200
    results = response.json()
    assert [item["source_name"] for item in results] == ["architecture.md", "other.txt"]
    assert results[0]["score"] == pytest.approx(1.0)
    assert results[1]["score"] == pytest.approx(0.0)
    assert results[0]["metadata_json"] == {"chunk_index": 0}
    assert (await client.delete("/api/v1/knowledge/architecture.md", headers=headers)).status_code == 204
    assert (await client.delete("/api/v1/knowledge/architecture.md", headers=headers)).status_code == 404
    await publish_knowledge(session)
    assert await session.scalar(select(func.count()).select_from(KnowledgeChunk)) == 1


async def test_chunk_overlap_and_validation(phase_client, monkeypatch):
    client, session = phase_client
    monkeypatch.setattr("app.services.rag_service._embed_texts", fake_embeddings)
    service = RAGService(session)
    assert await service.ingest_document("chunks.txt", "abcdefghij", chunk_size=4, overlap=1) == 3
    await publish_knowledge(session)
    chunks = (await session.scalars(
        select(KnowledgeChunk).where(KnowledgeChunk.source_name == "chunks.txt")
        .order_by(KnowledgeChunk.metadata_json["chunk_index"].as_integer())
    )).all()
    assert [chunk.content for chunk in chunks] == ["abcd", "defg", "ghij"]
    content = "x" * 800 + "y" * 100
    assert await service.ingest_document("defaults.txt", content) == 2
    await publish_knowledge(session)
    defaults = (await session.scalars(
        select(KnowledgeChunk).where(KnowledgeChunk.source_name == "defaults.txt")
        .order_by(KnowledgeChunk.metadata_json["chunk_index"].as_integer())
    )).all()
    assert [chunk.content for chunk in defaults] == [content[:800], content[700:]]
    for size, overlap in [(0, 0), (4, 4), (4, -1)]:
        with pytest.raises(ValueError):
            await service.ingest_document("bad.txt", "data", size, overlap)
    headers = await login(client)
    for payload in [
        {"source_name": "empty.txt", "content": "  "},
        {"source_name": " ", "content": "data"},
    ]:
        assert (await client.post("/api/v1/knowledge/ingest", headers=headers, json=payload)).status_code == 422
    assert (await client.post(
        "/api/v1/knowledge/ingest", headers=headers, files={"file": ("data.pdf", b"x")}
    )).status_code == 422
    assert (await client.post(
        "/api/v1/knowledge/ingest", headers=headers, files={"file": ("data.txt", b"\xff")}
    )).status_code == 422
    assert (await client.post(
        "/api/v1/knowledge/ingest", headers=headers,
        json={"source_name": "large.txt", "content": "x" * (2 * 1024 * 1024 + 1)},
    )).status_code == 413
    assert (await client.get(
        "/api/v1/knowledge/search", headers=headers, params={"q": " ", "top_k": 1}
    )).status_code == 422
    assert (await client.get(
        "/api/v1/knowledge/search", headers=headers, params={"q": "query", "top_k": 0}
    )).status_code == 422
    schema = (await client.get("/openapi.json")).json()
    assert set(schema["paths"]["/api/v1/knowledge/ingest"]["post"]["requestBody"]["content"]) == {
        "application/json", "multipart/form-data"
    }


async def test_embedding_failure_does_not_store_chunks(phase_client, monkeypatch):
    client, session = phase_client

    def fail(*args, **kwargs):
        raise EmbeddingError("Embedding model unavailable")

    monkeypatch.setattr("app.services.rag_service._embed_texts", fail)
    headers = await login(client)
    response = await client.post(
        "/api/v1/knowledge/ingest", headers=headers,
        json={"source_name": "failed.md", "content": "content"},
    )
    assert response.status_code == 503
    assert await session.scalar(select(func.count()).select_from(KnowledgeChunk)) == 0


@pytest.mark.skipif(
    os.environ.get("RAG_REAL_MODEL_TEST") != "1",
    reason="Set RAG_REAL_MODEL_TEST=1 to download and test the real embedding model",
)
async def test_real_model_semantic_search(phase_client):
    client, _ = phase_client
    headers = await login(client)
    for name, content in [
        ("architecture.md", "# Architecture\nPostgreSQL stores vector embeddings for semantic search."),
        ("unrelated.txt", "The cafeteria serves breakfast and coffee every morning."),
    ]:
        response = await client.post(
            "/api/v1/knowledge/ingest", headers=headers,
            files={"file": (name, content.encode(), "text/plain")},
        )
        assert response.status_code == 201, response.text
    response = await client.get(
        "/api/v1/knowledge/search", headers=headers,
        params={"q": "Which database stores embeddings for similarity search?", "top_k": 2},
    )
    assert response.status_code == 200, response.text
    results = response.json()
    assert results[0]["source_name"] == "architecture.md"
    assert results[0]["score"] > results[1]["score"]
