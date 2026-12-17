"""End-to-end grounded RAG query pipeline with abstention and deterministic citation validation."""

from dataclasses import dataclass

from app.models.enums import UserRole
from app.rag.citation_builder import ValidatedCitation, validate_and_build_citations
from app.rag.llm_service import LLMProvider
from app.rag.prompt_templates import (
    INSUFFICIENT_EVIDENCE_PREFIX,
    SYSTEM_PROMPT,
    build_grounded_user_prompt,
)
from app.rag.retriever import RAGRetriever

DEFAULT_ABSTENTION_MESSAGE = (
    "I could not find sufficient evidence in authorized company documents to answer "
    "that question. Please check whether the relevant policy has been uploaded or "
    "rephrase your question."
)


@dataclass(frozen=True, slots=True)
class RAGAnswer:
    """Structured output returned from a permission-filtered RAG query."""

    answer: str
    citations: list[ValidatedCitation]
    abstained: bool
    retrieved_count: int
    stripped_invalid_citations: list[int]
    model_used: str | None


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
        top_k: int | None = None,
        relevance_threshold: float | None = None,
    ) -> RAGAnswer:
        """Retrieve authorized chunks, enforce abstention when empty, and build grounded reply."""
        chunks = await self._retriever.retrieve(
            query=question,
            user_role=user_role,
            top_k=top_k,
            relevance_threshold=relevance_threshold,
        )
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

        if raw_response.upper().startswith(INSUFFICIENT_EVIDENCE_PREFIX):
            explanation = raw_response[len(INSUFFICIENT_EVIDENCE_PREFIX) :].strip()
            return RAGAnswer(
                answer=explanation or DEFAULT_ABSTENTION_MESSAGE,
                citations=[],
                abstained=True,
                retrieved_count=len(chunks),
                stripped_invalid_citations=[],
                model_used=self._llm.model_name,
            )

        validation = validate_and_build_citations(raw_response, chunks)
        return RAGAnswer(
            answer=validation.cleaned_answer,
            citations=validation.citations,
            abstained=False,
            retrieved_count=len(chunks),
            stripped_invalid_citations=validation.stripped_invalid_refs,
            model_used=self._llm.model_name,
        )
