"""Sentence-transformers adapter. Runs on GPU when EMBEDDING_DEVICE=cuda is available."""


class SentenceTransformerEmbedder:
    def __init__(self, *, model_name: str, dimensions: int, device: str,
                 passage_prefix: str = "", query_prefix: str = ""):
        self.model_name = model_name
        self.dimensions = dimensions
        self._device = device
        self._passage_prefix = passage_prefix
        self._query_prefix = query_prefix
        self._model = None

    def warmup(self) -> None:
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(self.model_name, device=self._device)

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return self._encode([self._passage_prefix + t for t in texts])

    def embed_query(self, text: str) -> list[float]:
        return self._encode([self._query_prefix + text])[0]

    def _encode(self, texts: list[str]) -> list[list[float]]:
        if self._model is None:
            self.warmup()
        vectors = self._model.encode(texts, normalize_embeddings=True, batch_size=32)
        return [v.tolist() for v in vectors]
