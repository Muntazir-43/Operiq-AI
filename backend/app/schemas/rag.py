"""Schemas for grounded RAG query requests and validated citation responses."""

from pydantic import BaseModel, ConfigDict, Field


class RagQueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=2, max_length=2000)


class CitationRead(BaseModel):
    index: int
    document_id: str
    document_title: str
    page_or_section: str
    snippet: str


class RagQueryResponse(BaseModel):
    answer: str
    citations: list[CitationRead]
    abstained: bool
    retrieved_count: int
    model_used: str | None = None
