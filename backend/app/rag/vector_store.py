"""Persistent ChromaDB vector store with server-side role metadata pre-filtering."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.models.enums import UserRole
from app.rag.chunking import DocumentChunk

COLLECTION_NAME = "nexus_knowledge_chunks"


@dataclass(frozen=True, slots=True)
class RetrievedChunk:
    """A retrieved chunk with provenance metadata and cosine similarity score."""

    chunk_id: str
    document_id: str
    document_title: str
    page_or_section: str
    chunk_index: int
    content: str
    raw_excerpt: str
    similarity: float
    content_hash: str | None = None

    def evidence_text(self, max_chars: int) -> str:
        """Recover the indexed passage without its search breadcrumb or preview truncation."""
        header = f"Document: {self.document_title} | Location: {self.page_or_section}\n\n"
        passage = (
            self.content[len(header):] if self.content.startswith(header) else self.raw_excerpt
        )
        return passage[:max_chars]


class VectorStore(Protocol):
    """Protocol for persistent vector storage with role-filtered search and cleanup."""

    def upsert_chunks(
        self,
        chunks: list[DocumentChunk],
        embeddings: list[list[float]],
        *,
        embedding_model: str,
    ) -> None: ...

    def query_for_role(
        self,
        *,
        query_embedding: list[float],
        role: UserRole,
        top_k: int,
    ) -> list[RetrievedChunk]: ...

    def delete_by_document_id(self, document_id: str) -> None: ...

    def count_by_document_id(self, document_id: str) -> int: ...


def build_role_metadata_flags(allowed_roles: tuple[str, ...] | list[str]) -> dict[str, bool]:
    """Encode allowed roles as scalar boolean metadata fields for ChromaDB pre-filtering."""
    role_set = set(allowed_roles)
    return {f"role_{role.value}": (role.value in role_set) for role in UserRole}


class ChromaVectorStore:
    """Persistent ChromaDB store enforcing RBAC pre-filtering inside every query."""

    def __init__(self, persist_dir: Path | str, collection_name: str = COLLECTION_NAME) -> None:
        self._persist_dir = Path(persist_dir)
        self._persist_dir.mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(
            path=str(self._persist_dir),
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        self._collection = self._client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def upsert_chunks(
        self,
        chunks: list[DocumentChunk],
        embeddings: list[list[float]],
        *,
        embedding_model: str,
    ) -> None:
        """Persist document chunks, vectors, provenance, and role ACL metadata."""
        if not chunks:
            return
        if len(chunks) != len(embeddings):
            raise ValueError("Chunks and embeddings length mismatch.")

        ids: list[str] = []
        documents: list[str] = []
        metadatas: list[dict[str, Any]] = []

        for chunk in chunks:
            ids.append(chunk.chunk_id)
            documents.append(chunk.content)
            meta: dict[str, Any] = {
                "document_id": chunk.document_id,
                "document_title": chunk.document_title,
                "file_type": chunk.file_type,
                "page_or_section": chunk.page_or_section,
                "chunk_index": chunk.chunk_index,
                "raw_excerpt": chunk.raw_excerpt[:1200],
                "content_hash": chunk.content_hash,
                "embedding_model": embedding_model,
            }
            meta.update(build_role_metadata_flags(chunk.allowed_roles))
            metadatas.append(meta)

        self._collection.upsert(
            ids=ids,
            embeddings=embeddings,  # type: ignore[arg-type]
            documents=documents,
            metadatas=metadatas,  # type: ignore[arg-type]
        )

    def query_for_role(
        self,
        *,
        query_embedding: list[float],
        role: UserRole,
        top_k: int,
    ) -> list[RetrievedChunk]:
        """Run dense cosine retrieval pre-filtered inside ChromaDB by the caller's role."""
        total = self._collection.count()
        if total == 0:
            return []

        role_filter: dict[str, Any] = {f"role_{role.value}": True}
        result = self._collection.query(
            query_embeddings=[query_embedding],  # type: ignore[arg-type]
            n_results=min(top_k, total),
            where=role_filter,
            include=["documents", "metadatas", "distances"],
        )

        ids_list = (result.get("ids") or [[]])[0]
        docs_list = (result.get("documents") or [[]])[0]
        metas_list = (result.get("metadatas") or [[]])[0]
        dists_list = (result.get("distances") or [[]])[0]

        retrieved: list[RetrievedChunk] = []
        for cid, doc_text, meta, dist in zip(
            ids_list, docs_list, metas_list, dists_list, strict=False
        ):
            if meta is None:
                continue
            # Cosine distance in ChromaDB is (1 - cosine_similarity) in [0, 2]
            similarity = max(0.0, min(1.0, 1.0 - float(dist)))
            raw_idx = meta.get("chunk_index", 0)
            chunk_index = int(raw_idx) if isinstance(raw_idx, int | float | str) else 0
            retrieved.append(
                RetrievedChunk(
                    chunk_id=str(cid),
                    document_id=str(meta.get("document_id", "")),
                    document_title=str(meta.get("document_title", "Untitled Document")),
                    page_or_section=str(meta.get("page_or_section", "Document")),
                    chunk_index=chunk_index,
                    content=str(doc_text or ""),
                    raw_excerpt=str(meta.get("raw_excerpt") or doc_text or ""),
                    similarity=similarity,
                    content_hash=str(meta.get("content_hash") or "") or None,
                )
            )
        return retrieved

    def delete_by_document_id(self, document_id: str) -> None:
        """Delete all vector chunks belonging to a document ID."""
        self._collection.delete(where={"document_id": document_id})

    def count_by_document_id(self, document_id: str) -> int:
        """Count remaining chunks in ChromaDB for a given document ID."""
        res = self._collection.get(where={"document_id": document_id}, include=[])
        ids = res.get("ids") or []
        return len(ids)
