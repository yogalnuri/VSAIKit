"""Knowledge map use case: 2D chunk layout and document similarity graph. Depends only on ports."""

import math
from typing import Protocol

from app.application.ports import ChunkStore

MAX_POINTS = 3000
EDGE_THRESHOLD = 0.35
MAX_EDGES = 200


class Projector(Protocol):
    def project(self, vectors: list[list[float]]) -> list[tuple[float, float]]: ...


class BuildKnowledgeMap:
    def __init__(self, store: ChunkStore, projector: Projector):
        self._store = store
        self._projector = projector

    def __call__(self) -> dict:
        rows = self._store.stored_vectors(MAX_POINTS)
        if not rows:
            return {"points": [], "documents": [], "edges": []}
        coords = self._projector.project([row.vector for row in rows])
        points = [
            {"source_name": row.source_name, "chunk_index": row.chunk_index, "x": x, "y": y}
            for row, (x, y) in zip(rows, coords, strict=True)
        ]
        groups: dict[str, list[list[float]]] = {}
        for row in rows:
            groups.setdefault(row.source_name, []).append(row.vector)
        centroids = {name: _unit(_mean(vectors)) for name, vectors in groups.items()}
        documents = [{"source_name": name, "chunks": len(vectors)} for name, vectors in sorted(groups.items())]
        return {"points": points, "documents": documents, "edges": _edges(centroids)}


def _edges(centroids: dict[str, list[float]]) -> list[dict]:
    names = sorted(centroids)
    pairs = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            similarity = sum(x * y for x, y in zip(centroids[a], centroids[b], strict=True))
            if similarity >= EDGE_THRESHOLD:
                pairs.append({"source": a, "target": b, "similarity": round(similarity, 4)})
    pairs.sort(key=lambda edge: edge["similarity"], reverse=True)
    return pairs[:MAX_EDGES]


def _mean(vectors: list[list[float]]) -> list[float]:
    size = len(vectors)
    return [sum(column) / size for column in zip(*vectors, strict=True)]


def _unit(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [x / norm for x in vector]
