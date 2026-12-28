"""Request and response contracts for the stateless agent endpoint."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.schemas.rag import CitationRead


class AgentQueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]


class AgentTicketReference(BaseModel):
    index: int
    ticket_id: str
    ticket_key: str
    title: str


class AgentQueryResponse(BaseModel):
    answer: str
    citations: list[CitationRead]
    ticket_references: list[AgentTicketReference]
    abstained: bool
