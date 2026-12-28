"""Request-local evidence tokens and public citation formatting."""

import re
from uuid import uuid4

from app.rag.citation_builder import validate_and_build_citations
from app.rag.prompt_templates import INSUFFICIENT_EVIDENCE_PREFIX, clean_partial_answer
from app.rag.vector_store import RetrievedChunk
from app.schemas.agent import AgentQueryResponse, AgentTicketReference
from app.schemas.rag import CitationRead
from app.schemas.ticket import TicketRead

_EVIDENCE_TOKEN = re.compile(r"\[\[([^\[\]]*)\]\]")
_DISPLAY_REFERENCE = re.compile(r"\[[ \t]*T?[0-9]+(?:[ \t]*,[ \t]*T?[0-9]+)*[ \t]*\]")


def abstention() -> AgentQueryResponse:
    return AgentQueryResponse(
        answer="I couldn't verify an answer in the policies and tickets available to Agent mode.",
        citations=[],
        ticket_references=[],
        abstained=True,
    )


class EvidenceRegistry:
    def __init__(self) -> None:
        self.documents: dict[str, RetrievedChunk] = {}
        self.tickets: dict[str, TicketRead] = {}

    def add_document(self, chunk: RetrievedChunk) -> str:
        key = f"doc-{uuid4().hex}"
        self.documents[key] = chunk
        return f"[[{key}]]"

    def add_ticket(self, snapshot: TicketRead) -> str:
        for key, registered in self.tickets.items():
            if registered.id == snapshot.id and registered.updated_at == snapshot.updated_at:
                return f"[[{key}]]"
        key = f"ticket-{uuid4().hex}"
        self.tickets[key] = snapshot
        return f"[[{key}]]"

    def render(self, answer: str) -> AgentQueryResponse:
        if answer.lstrip().upper().startswith(INSUFFICIENT_EVIDENCE_PREFIX):
            return abstention()

        documents: dict[str, int] = {}
        tickets: dict[str, int] = {}

        def replace(match: re.Match[str]) -> str:
            key = match[1]
            if key in self.documents:
                return f"[{documents.setdefault(key, len(documents) + 1)}]"
            if key in self.tickets:
                return f"[T{tickets.setdefault(key, len(tickets) + 1)}]"
            return ""

        clean_answer = _EVIDENCE_TOKEN.sub(
            replace, _DISPLAY_REFERENCE.sub("", clean_partial_answer(answer))
        ).strip()
        prose = _DISPLAY_REFERENCE.sub("", clean_answer)
        if (
            not (documents or tickets)
            or "[[" in clean_answer
            or "]]" in clean_answer
            or not any(character.isalnum() for character in prose)
        ):
            return abstention()

        validated = validate_and_build_citations(
            clean_answer, [self.documents[key] for key in documents]
        )
        return AgentQueryResponse(
            answer=validated.cleaned_answer,
            citations=[
                CitationRead.model_validate(c, from_attributes=True) for c in validated.citations
            ],
            ticket_references=[
                AgentTicketReference(
                    index=index,
                    ticket_id=self.tickets[key].id,
                    ticket_key=self.tickets[key].ticket_key,
                    title=self.tickets[key].title,
                )
                for key, index in tickets.items()
            ],
            abstained=False,
        )
