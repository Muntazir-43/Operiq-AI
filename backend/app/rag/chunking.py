"""Structure-aware text chunking with provenance metadata preservation."""

import re
from dataclasses import dataclass

from app.rag.document_loader import ExtractedSection

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True, slots=True)
class DocumentChunk:
    """An indexable chunk carrying immutable provenance and role-visibility metadata."""

    chunk_id: str
    document_id: str
    document_title: str
    file_type: str
    page_or_section: str
    chunk_index: int
    content: str
    raw_excerpt: str
    allowed_roles: tuple[str, ...]
    content_hash: str


def _split_long_block(text: str, max_chars: int, overlap: int) -> list[str]:
    """Split a long block along paragraph, sentence, or word boundaries."""
    if len(text) <= max_chars:
        return [text]

    units = [p.strip() for p in text.split("\n\n") if p.strip()]
    if len(units) == 1:
        units = [s.strip() for s in _SENTENCE_SPLIT_RE.split(text) if s.strip()]

    pieces: list[str] = []
    current = ""

    for unit in units:
        if len(unit) > max_chars:
            # Flush existing buffer first
            if current:
                pieces.append(current.strip())
                current = ""
            # Hard-split very long unit by words
            words = unit.split()
            word_buf = ""
            for word in words:
                candidate = f"{word_buf} {word}".strip() if word_buf else word
                if len(candidate) <= max_chars:
                    word_buf = candidate
                else:
                    if word_buf:
                        pieces.append(word_buf)
                    word_buf = word[:max_chars]
            if word_buf:
                current = word_buf
            continue

        sep = "\n\n" if current else ""
        if len(current) + len(sep) + len(unit) <= max_chars:
            current = f"{current}{sep}{unit}"
        else:
            if current:
                pieces.append(current.strip())
            tail = current[-overlap:].strip() if overlap > 0 and current else ""
            current = (
                f"{tail}\n{unit}".strip() if tail and len(tail) + len(unit) < max_chars else unit
            )

    if current.strip():
        pieces.append(current.strip())

    return pieces


def chunk_sections(
    *,
    document_id: str,
    document_title: str,
    file_type: str,
    content_hash: str,
    allowed_roles: list[str],
    sections: list[ExtractedSection],
    chunk_size: int = 1600,
    chunk_overlap: int = 200,
) -> list[DocumentChunk]:
    """Split extracted document sections into bounded chunks with context breadcrumbs."""
    safe_overlap = min(chunk_overlap, max(0, chunk_size // 3))
    roles_tuple = tuple(sorted(set(allowed_roles)))
    chunks: list[DocumentChunk] = []
    chunk_index = 0

    for section in sections:
        raw_pieces = _split_long_block(section.text, max_chars=chunk_size, overlap=safe_overlap)
        for piece in raw_pieces:
            cleaned = piece.strip()
            if not cleaned:
                continue
            breadcrumb = f"Document: {document_title} | Location: {section.page_or_section}"
            enriched = f"{breadcrumb}\n\n{cleaned}"
            chunks.append(
                DocumentChunk(
                    chunk_id=f"{document_id}::chunk_{chunk_index}",
                    document_id=document_id,
                    document_title=document_title,
                    file_type=file_type,
                    page_or_section=section.page_or_section,
                    chunk_index=chunk_index,
                    content=enriched,
                    raw_excerpt=cleaned,
                    allowed_roles=roles_tuple,
                    content_hash=content_hash,
                )
            )
            chunk_index += 1

    return chunks
