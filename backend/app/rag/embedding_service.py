"""Lightweight ONNX-based embedding service using FastEmbed (zero PyTorch dependency)."""

import threading
from pathlib import Path
from typing import Protocol

from fastembed import TextEmbedding


class Embedder(Protocol):
    """Protocol for embedding providers so tests can inject deterministic fakes."""

    @property
    def model_name(self) -> str: ...

    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, query: str) -> list[float]: ...


class FastEmbedService:
    """Lazy-loaded ONNX Runtime text embedder powered by FastEmbed."""

    def __init__(
        self,
        model_name: str = "BAAI/bge-small-en-v1.5",
        cache_dir: Path | None = None,
    ) -> None:
        self._model_name = model_name
        self._cache_dir = cache_dir
        self._model: TextEmbedding | None = None
        self._lock = threading.Lock()

    @property
    def model_name(self) -> str:
        return self._model_name

    def _get_model(self) -> TextEmbedding:
        if self._model is None:
            with self._lock:
                if self._model is None:
                    if self._cache_dir is not None:
                        self._cache_dir.mkdir(parents=True, exist_ok=True)
                        self._model = TextEmbedding(
                            model_name=self._model_name,
                            cache_dir=str(self._cache_dir),
                        )
                    else:
                        self._model = TextEmbedding(model_name=self._model_name)
        return self._model

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of document passages into float32 vectors."""
        if not texts:
            return []
        model = self._get_model()
        vectors = list(model.embed(texts))
        return [vec.tolist() for vec in vectors]

    def embed_query(self, query: str) -> list[float]:
        """Embed a single user search query."""
        model = self._get_model()
        vectors = list(model.query_embed(query))
        return [float(x) for x in vectors[0].tolist()]
