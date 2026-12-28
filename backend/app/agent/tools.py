"""The four read-only agent tools and their backend authorization checks."""

import asyncio
from dataclasses import replace
from typing import Annotated
from uuid import UUID

from langchain.tools import ToolRuntime, tool
from pydantic import Field, StringConstraints
from sqlalchemy import select, tuple_

from app.agent.context import AgentContext
from app.core.errors import ExternalServiceError
from app.models.document import Document
from app.models.enums import TicketCategory, TicketPriority, TicketStatus
from app.models.ticket import Ticket
from app.rag.vector_store import RetrievedChunk
from app.schemas.ticket import TicketRead
from app.services.ticket_service import generate_ticket_summary, list_tickets

TicketIdentifier = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        pattern=r"^(?:NX-[0-9]{1,29}|[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})$",
    ),
]


def _ticket_fields(snapshot: TicketRead, evidence_id: str) -> dict[str, str]:
    return {
        "evidence_id": evidence_id,
        "ticket_key": snapshot.ticket_key,
        "title": snapshot.title,
        "status": snapshot.status,
        "priority": snapshot.priority,
        "category": snapshot.category,
    }


async def _ticket_snapshot(context: AgentContext, identifier: str) -> TicketRead:
    by_key = identifier.startswith("NX-")
    return await context.ticket_snapshot(
        identifier if by_key else str(UUID(identifier)), by_key=by_key
    )


@tool
async def search_knowledge_base(
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)],
    runtime: ToolRuntime[AgentContext],
    top_k: Annotated[int, Field(ge=1, le=5)] | None = None,
) -> list[dict[str, str]]:
    """Find authorized sample policies and procedures. Include the topic and facts requested."""
    context = runtime.context
    async with context.sessions() as db:
        role = await context.check_user(db)

    async def retrieve() -> list[RetrievedChunk]:
        try:
            return await context.retriever.retrieve(
                query=query,
                user_role=role,
                top_k=top_k or min(5, context.budget.settings.rag_top_k),
            )
        finally:
            context.retrieval_slots.release()

    await context.retrieval_slots.acquire()
    search = asyncio.create_task(retrieve())
    try:
        # A timed-out embedding worker still occupies its slot until it exits.
        chunks = await asyncio.shield(search)
    except asyncio.CancelledError:
        search.add_done_callback(lambda task: None if task.cancelled() else task.exception())
        raise

    result: list[dict[str, str]] = []
    async with context.sessions() as db:
        await context.check_user(db)
        for chunk in chunks:
            row = await db.get(Document, chunk.document_id)
            spec = context.document_spec(row, chunk)
            if spec is None:
                continue
            safe_chunk = replace(
                chunk,
                document_title=spec.title,
                page_or_section=chunk.page_or_section[:160],
                raw_excerpt=chunk.evidence_text(1600),
                content="",
            )
            result.append(
                {
                    "evidence_id": context.evidence.add_document(safe_chunk),
                    "title": safe_chunk.document_title,
                    "location": safe_chunk.page_or_section,
                    "excerpt": safe_chunk.raw_excerpt,
                }
            )
    return result


@tool
async def search_support_tickets(
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)],
    runtime: ToolRuntime[AgentContext],
    status: TicketStatus | None = None,
    priority: TicketPriority | None = None,
    category: TicketCategory | None = None,
) -> list[dict[str, str]]:
    """Search up to five synthetic support tickets by query and optional filters."""
    context = runtime.context
    async with context.sessions() as db:
        await context.check_user(db, ticket_staff=True)
        signatures = [
            (spec.ticket_key, spec.title, spec.description, spec.requester_name)
            for spec in context.scope.tickets.values()
        ]
        demo_ids = set(
            (
                await db.scalars(
                    select(Ticket.id).where(
                        tuple_(
                            Ticket.ticket_key,
                            Ticket.title,
                            Ticket.description,
                            Ticket.requester_name,
                        ).in_(signatures)
                    )
                )
            ).all()
        )
        rows, _ = await list_tickets(
            db,
            q=query,
            status=status,
            priority=priority,
            category=category,
            limit=5,
            ticket_ids=demo_ids,
        )
        return [
            _ticket_fields(row, context.evidence.add_ticket(row))
            for row in rows
            if context.scope.permits_ticket(row)
        ]


@tool
async def get_ticket_details(
    identifier: TicketIdentifier,
    runtime: ToolRuntime[AgentContext],
) -> dict[str, str]:
    """Read one synthetic support ticket by exact NX key or UUID."""
    context = runtime.context
    snapshot = await _ticket_snapshot(context, identifier)
    return {
        **_ticket_fields(snapshot, context.evidence.add_ticket(snapshot)),
        "description": snapshot.description[:1000],
    }


@tool
async def summarize_support_ticket(
    identifier: TicketIdentifier,
    runtime: ToolRuntime[AgentContext],
) -> dict[str, str]:
    """Summarize one synthetic ticket by exact NX key or UUID without saving it."""
    context = runtime.context
    snapshot = await _ticket_snapshot(context, identifier)
    evidence_id = context.evidence.add_ticket(snapshot)
    summary = await generate_ticket_summary(snapshot, llm=context, include_people=False)
    if not summary.strip():
        raise ExternalServiceError("The ticket summary was empty.")
    await context.check_evidence()
    return {
        **_ticket_fields(snapshot, evidence_id),
        "description": snapshot.description[:1000],
        "summary": summary,
    }


TICKET_TOOLS = [search_support_tickets, get_ticket_details, summarize_support_ticket]
