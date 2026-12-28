"""End-to-end grounded RAG query pipeline with abstention and deterministic citation validation."""

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.models.enums import UserRole
from app.rag.citation_builder import (
    ValidatedCitation,
    has_answer_text,
    validate_and_build_citations,
)
from app.rag.llm_service import LLMProvider
from app.rag.prompt_templates import (
    INSUFFICIENT_EVIDENCE_PREFIX,
    SYSTEM_PROMPT,
    build_grounded_user_prompt,
    clean_partial_answer,
)
from app.rag.retriever import RAGRetriever

DEFAULT_ABSTENTION_MESSAGE = (
    "I could not find sufficient evidence in authorized company documents to answer "
    "that question. Please check whether the relevant policy has been uploaded or "
    "rephrase your question."
)
_FOLLOWUP = re.compile(
    r"\b(?:it|they|them|these|those|that)\b|^(?:and\b|what about\b|how about\b)",
    re.IGNORECASE,
)


def retrieval_query(question: str, history: list[tuple[str, str]] | None) -> str:
    """Give a short, referential question the topic of the latest independent user turn."""
    if not history or len(question.split()) > 18 or not _FOLLOWUP.search(question):
        return question
    for role, earlier in reversed(history):
        if role == "user" and not _FOLLOWUP.search(earlier):
            return f"{earlier.strip()[:300]}\n{question}"
    return question


@dataclass(frozen=True, slots=True)
class RAGAnswer:
    """Structured output returned from a permission-filtered RAG query."""

    answer: str
    citations: list[ValidatedCitation]
    abstained: bool
    retrieved_count: int
    stripped_invalid_citations: list[int]
    model_used: str | None
    source_document_ids: frozenset[str] = frozenset()


class RAGPipeline:
    """Coordinate role-filtered dense retrieval, grounded LLM generation, and citation checks."""

    def __init__(self, *, retriever: RAGRetriever, llm: LLMProvider) -> None:
        self._retriever = retriever
        self._llm = llm

    async def answer_question(
        self,
        *,
        question: str,
        user_role: UserRole,
        history: list[tuple[str, str]] | None = None,
        history_document_ids: frozenset[str] = frozenset(),
        authorize: Callable[[set[str]], Awaitable[set[str]]] | None = None,
        top_k: int | None = None,
        relevance_threshold: float | None = None,
    ) -> RAGAnswer:
        """Retrieve authorized chunks, enforce abstention when empty, and build grounded reply."""
        query = retrieval_query(question, history)
        if (
            query != question
            and authorize is not None
            and not history_document_ids <= await authorize(set(history_document_ids))
        ):
            query = question
            history = None
            history_document_ids = frozenset()
        chunks = await self._retriever.retrieve(
            query=query,
            user_role=user_role,
            top_k=top_k,
            relevance_threshold=relevance_threshold,
        )
        source_ids = {chunk.document_id for chunk in chunks}
        if authorize is not None:
            allowed = await authorize(source_ids | history_document_ids)
            chunks = [chunk for chunk in chunks if chunk.document_id in allowed]
            source_ids &= allowed
            if not history_document_ids <= allowed:
                history = None
                history_document_ids = frozenset()
                if query != question:
                    chunks = []
        if not chunks:
            return RAGAnswer(
                answer=DEFAULT_ABSTENTION_MESSAGE,
                citations=[],
                abstained=True,
                retrieved_count=0,
                stripped_invalid_citations=[],
                model_used=None,
            )

        user_prompt = build_grounded_user_prompt(question=question, chunks=chunks, history=history)
        raw_response = await self._llm.generate(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=user_prompt,
        )

        dependencies = source_ids | history_document_ids
        revoked = authorize is not None and not dependencies <= await authorize(dependencies)
        if revoked or raw_response.lstrip().upper().startswith(INSUFFICIENT_EVIDENCE_PREFIX):
            return RAGAnswer(
                answer=DEFAULT_ABSTENTION_MESSAGE,
                citations=[],
                abstained=True,
                retrieved_count=len(chunks),
                stripped_invalid_citations=[],
                model_used=self._llm.model_name,
            )

        validation = validate_and_build_citations(clean_partial_answer(raw_response), chunks)
        answered = bool(validation.citations) and has_answer_text(validation.cleaned_answer)
        return RAGAnswer(
            answer=validation.cleaned_answer if answered else DEFAULT_ABSTENTION_MESSAGE,
            citations=validation.citations if answered else [],
            abstained=not answered,
            retrieved_count=len(chunks),
            stripped_invalid_citations=validation.stripped_invalid_refs,
            model_used=self._llm.model_name,
            source_document_ids=frozenset(dependencies) if answered else frozenset(),
        )
