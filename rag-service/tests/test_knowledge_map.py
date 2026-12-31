"""Knowledge map: PCA projection and document similarity edges."""

from app.application.knowledge_map import BuildKnowledgeMap
from app.application.ports import StoredVector
from app.infrastructure.pca_projector import PcaProjector


class FakeStore:
    def __init__(self, rows):
        self.rows = rows

    def stored_vectors(self, limit):
        return self.rows[:limit]


def test_map_groups_chunks_by_document_and_links_similar_documents() -> None:
    rows = [
        StoredVector("guia.md", 0, [1.0, 0.0, 0.0]),
        StoredVector("guia.md", 1, [0.9, 0.1, 0.0]),
        StoredVector("manual.md", 0, [0.95, 0.05, 0.0]),
        StoredVector("facturas.md", 0, [0.0, 0.0, 1.0]),
    ]
    result = BuildKnowledgeMap(FakeStore(rows), PcaProjector())()
    assert len(result["points"]) == 4
    assert {"source_name": "guia.md", "chunks": 2} in result["documents"]
    linked = {(e["source"], e["target"]) for e in result["edges"]}
    assert ("guia.md", "manual.md") in linked
    assert all("facturas.md" not in pair for pair in linked)


def test_map_is_empty_without_chunks() -> None:
    assert BuildKnowledgeMap(FakeStore([]), PcaProjector())() == {"points": [], "documents": [], "edges": []}
