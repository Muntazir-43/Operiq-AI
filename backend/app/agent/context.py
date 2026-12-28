"""Trusted runtime state and data boundaries for an individual agent request."""

import asyncio
from collections import Counter
from dataclasses import dataclass, field

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.evidence import EvidenceRegistry
from app.core.config import Settings
from app.core.errors import AppError, AuthorizationError, NotFoundError
from app.db.seed_sample_docs import SAMPLE_DOC_SPECS, SAMPLE_DOCS_DIR, SampleDocSpec
from app.db.seed_sample_tickets import DEMO_TICKETS, DemoTicketSpec
from app.models.document import Document
from app.models.enums import DocumentStatus, UserRole
from app.models.ticket import Ticket
from app.models.user import User
from app.rag.retriever import RAGRetriever
from app.rag.text_processor import compute_sha256
from app.rag.vector_store import RetrievedChunk
from app.schemas.ticket import TicketRead
from app.services.ticket_service import ASSIGNABLE_ROLES, get_ticket_detail

_LEGACY_MANAGER_POLICY = "19308d09c0c533cec5389b4c5c6f7dc60ddbdab3c5a865d8b632d8d5ca0e30d3"


class EvidenceRevoked(Exception):
    """Previously supplied evidence can no longer be used."""


def limit_error() -> AppError:
    return AppError("The agent reached its execution limit.", code="agent_limit", status_code=503)


@dataclass(frozen=True, slots=True)
class DemoScope:
    documents: dict[str, SampleDocSpec]
    tickets: dict[str, DemoTicketSpec]

    @classmethod
    def load(cls) -> "DemoScope":
        # Keep the exact old fictional revision readable under its original access policy.
        manager_policy = next(
            spec for spec in SAMPLE_DOC_SPECS if spec.filename == "05_manager_restricted_policy.txt"
        )
        documents = {_LEGACY_MANAGER_POLICY: manager_policy}
        documents.update(
            {
                compute_sha256(path.read_bytes()): spec
                for spec in SAMPLE_DOC_SPECS
                if (path := SAMPLE_DOCS_DIR / spec.filename).is_file()
            }
        )
        return cls(
            documents,
            {spec.ticket_key: spec for spec in DEMO_TICKETS},
        )

    def permits_ticket(self, ticket: Ticket | TicketRead) -> bool:
        spec = self.tickets.get(ticket.ticket_key)
        return spec is not None and (ticket.title, ticket.description, ticket.requester_name) == (
            spec.title,
            spec.description,
            spec.requester_name,
        )


@dataclass(slots=True)
class AgentBudget:
    settings: Settings
    model_calls: int = 0
    provider_attempts: int = 0
    tools: Counter[str] = field(default_factory=Counter)

    def take_model_call(self) -> None:
        if self.model_calls >= self.settings.agent_max_provider_calls:
            raise limit_error()
        self.model_calls += 1

    def take_tool_call(self, name: str) -> None:
        if self.tools.total() >= self.settings.agent_max_tools:
            raise limit_error()
        if name == "summarize_support_ticket" and self.tools[name]:
            raise limit_error()
        self.tools[name] += 1


@dataclass(slots=True)
class AgentContext:
    user_id: str
    initial_role: UserRole
    sessions: async_sessionmaker[AsyncSession]
    retriever: RAGRetriever
    scope: DemoScope
    budget: AgentBudget
    model: BaseChatModel
    retrieval_slots: asyncio.Semaphore
    evidence: EvidenceRegistry = field(default_factory=EvidenceRegistry)
    tool_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def check_user(self, db: AsyncSession, *, ticket_staff: bool = False) -> UserRole:
        user = await db.get(User, self.user_id, populate_existing=True)
        if user is None or not user.is_active or user.role != self.initial_role.value:
            raise AuthorizationError("Your access changed. Start a new agent request.")
        if ticket_staff and user.role not in ASSIGNABLE_ROLES:
            raise AuthorizationError()
        return self.initial_role

    def document_spec(self, row: Document | None, chunk: RetrievedChunk) -> SampleDocSpec | None:
        if (
            row is None
            or row.status != DocumentStatus.INDEXED.value
            or self.initial_role.value not in row.allowed_roles
            or row.content_hash != chunk.content_hash
        ):
            return None
        spec = self.scope.documents.get(row.content_hash)
        return spec if spec is not None and self.initial_role.value in spec.allowed_roles else None

    async def check_evidence(self) -> None:
        """Reject an answer or another model call if any supplied evidence is no longer valid."""
        async with self.sessions() as db:
            await self.check_user(db, ticket_staff=bool(self.evidence.tickets))
            for chunk in self.evidence.documents.values():
                row = await db.get(Document, chunk.document_id)
                if self.document_spec(row, chunk) is None:
                    raise EvidenceRevoked()
            for snapshot in self.evidence.tickets.values():
                ticket = await db.get(Ticket, snapshot.id)
                if (
                    ticket is None
                    or not self.scope.permits_ticket(ticket)
                    or ticket.updated_at != snapshot.updated_at
                ):
                    raise EvidenceRevoked()

    async def ticket_snapshot(self, identifier: str, *, by_key: bool = False) -> TicketRead:
        async with self.sessions() as db:
            await self.check_user(db, ticket_staff=True)
            snapshot = await get_ticket_detail(db, identifier, by_key=by_key)
            if not self.scope.permits_ticket(snapshot):
                raise NotFoundError("Support ticket not found")
            return snapshot

    @property
    def model_name(self) -> str:
        return self.budget.settings.llm_model

    async def generate(self, *, system_prompt: str, user_prompt: str) -> str:
        """Use the same bounded, retry-free model for the existing summary service."""
        await self.check_evidence()
        self.budget.take_model_call()
        response = await self.model.ainvoke(
            [SystemMessage(system_prompt), HumanMessage(user_prompt)]
        )
        return response.text[:1600]
