"""Deterministic citation reference validation and structured citation builder.

Note: This module deterministically validates that every `[n]` marker emitted by the LLM
maps to an actual retrieved chunk in `1..len(chunks)` for the current request and removes
out-of-range fabricated citation indices. It verifies citation *reference provenance*, not
semantic entailment of every sentence.
"""

import re
from dataclasses import dataclass

from app.rag.vector_store import RetrievedChunk

_CITATION_REF_RE = re.compile(r"\[(\d+)\]")
_EXTRA_SPACE_RE = re.compile(r"[ \t]{2,}")


@dataclass(frozen=True, slots=True)
class ValidatedCitation:
    """A structured citation pointing to a chunk retrieved during the current request."""

    index: int
    document_id: str
    document_title: str
    page_or_section: str
    snippet: str


@dataclass(frozen=True, slots=True)
class CitationValidationResult:
    """Cleaned answer text alongside validated citations and stripped invalid refs."""

    cleaned_answer: str
    citations: list[ValidatedCitation]
    stripped_invalid_refs: list[int]


def _make_snippet(text: str, max_chars: int = 320) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max_chars - 1].rstrip() + "…"


def validate_and_build_citations(
    raw_answer: str,
    retrieved_chunks: list[RetrievedChunk],
) -> CitationValidationResult:
    """Validate `[n]` markers against current-request retrieved chunks and strip invalid refs."""
    max_index = len(retrieved_chunks)
    valid_indices_in_order: list[int] = []
    seen_valid: set[int] = set()
    stripped_invalid: list[int] = []

    def _replace_match(match: re.Match[str]) -> str:
        idx = int(match.group(1))
        if 1 <= idx <= max_index:
            if idx not in seen_valid:
                seen_valid.add(idx)
                valid_indices_in_order.append(idx)
            return f"[{idx}]"
        stripped_invalid.append(idx)
        return ""

    cleaned = _CITATION_REF_RE.sub(_replace_match, raw_answer)
    cleaned = _EXTRA_SPACE_RE.sub(" ", cleaned).replace(" .", ".").replace(" ,", ",").strip()

    citations: list[ValidatedCitation] = []
    for idx in valid_indices_in_order:
        chunk = retrieved_chunks[idx - 1]
        citations.append(
            ValidatedCitation(
                index=idx,
                document_id=chunk.document_id,
                document_title=chunk.document_title,
                page_or_section=chunk.page_or_section,
                snippet=_make_snippet(chunk.raw_excerpt),
            )
        )

    return CitationValidationResult(
        cleaned_answer=cleaned,
        citations=citations,
        stripped_invalid_refs=stripped_invalid,
    )
