"""PCA projection of chunk embeddings to 2D with numpy (already a dependency of sentence-transformers)."""

import numpy as np


class PcaProjector:
    def project(self, vectors: list[list[float]]) -> list[tuple[float, float]]:
        if not vectors:
            return []
        x = np.asarray(vectors, dtype=np.float64)
        x = x - x.mean(axis=0)
        _, _, vt = np.linalg.svd(x, full_matrices=False)
        components = np.zeros((x.shape[1], 2))
        k = min(2, vt.shape[0])
        components[:, :k] = vt[:k].T
        coords = x @ components
        scale = np.abs(coords).max(axis=0)
        scale[scale == 0] = 1.0
        coords = coords / scale
        return [(float(a), float(b)) for a, b in coords]
