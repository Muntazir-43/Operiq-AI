"""Dense vector retriever with role pre-filtering and configurable relevance threshold."""

import asyncio

from app.models.enums import UserRole
from app.rag.embedding_service import Embedder
from app.rag.vector_store import RetrievedChunk, VectorStore


class RAGRetriever:
    """Retrieve authorized chunks clearing the configured cosine similarity floor."""

    def __init__(
        self,
        *,
        embedder: Embedder,
        vector_store: VectorStore,
        top_k: int = 5,
        relevance_threshold: float = 0.35,
    ) -> None:
        self._embedder = embedder
        self._vector_store = vector_store
        self._top_k = top_k
        self._relevance_threshold = relevance_threshold

    async def retrieve(
        self,
        *,
        query: str,
        user_role: UserRole,
        top_k: int | None = None,
        relevance_threshold: float | None = None,
    ) -> list[RetrievedChunk]:
        """Embed query and return authorized chunks passing the relevance threshold."""
        cleaned_query = query.strip()
        if not cleaned_query:
            return []

        effective_k = top_k if top_k is not None else self._top_k
        effective_threshold = (
            relevance_threshold if relevance_threshold is not None else self._relevance_threshold
        )

        query_vec = await asyncio.to_thread(self._embedder.embed_query, cleaned_query)
        candidates = await asyncio.to_thread(
            self._vector_store.query_for_role,
            query_embedding=query_vec,
            role=user_role,
            top_k=effective_k,
        )

        filtered = [chunk for chunk in candidates if chunk.similarity >= effective_threshold]
        filtered.sort(key=lambda item: item.similarity, reverse=True)
        return filtered
