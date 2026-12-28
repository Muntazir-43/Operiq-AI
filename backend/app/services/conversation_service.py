"""User-scoped conversation persistence and atomic RAG turn execution service."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppError, NotFoundError
from app.models.conversation import Conversation, Message
from app.models.enums import MessageRole, UserRole
from app.models.user import User
from app.rag.pipeline import RAGAnswer, RAGPipeline
from app.schemas.conversation import MessageRead
from app.services.document_access import accessible_document_ids, check_prompt_documents

DEFAULT_CONVERSATION_TITLE = "New Conversation"
HIDDEN_MESSAGE = "This message is unavailable because its source access cannot be verified."


@dataclass(frozen=True, slots=True)
class TurnResult:
    """Persisted conversation turn with RAG metadata."""

    conversation: Conversation
    user_message: Message
    assistant_message: Message
    retrieved_count: int
    model_used: str | None


def _derive_conversation_title(question: str, max_chars: int = 72) -> str:
    compact = " ".join(question.strip().split())
    if not compact:
        return DEFAULT_CONVERSATION_TITLE
    if len(compact) <= max_chars:
        return compact
    return compact[: max_chars - 1].rstrip() + "…"


def _serialize_citations(rag_answer: RAGAnswer) -> list[dict[str, Any]] | None:
    if not rag_answer.citations:
        return None
    return [
        {
            "index": c.index,
            "document_id": c.document_id,
            "document_title": c.document_title,
            "page_or_section": c.page_or_section,
            "snippet": c.snippet,
        }
        for c in rag_answer.citations
    ]


def _message_sources(message: Message) -> set[str] | None:
    sources = message.source_document_ids
    if not isinstance(sources, list) or not all(isinstance(item, str) and item for item in sources):
        return None
    # A contradictory stored citation is also incomplete provenance.
    ids = set(sources)
    if any(
        not isinstance(citation, dict) or citation.get("document_id") not in sources
        for citation in message.citations_json or []
    ):
        return None
    return ids


async def _message_access(
    db: AsyncSession, user_id: str, messages: list[Message]
) -> list[tuple[Message, set[str] | None]]:
    provenance = [(message, _message_sources(message)) for message in messages]
    allowed = await accessible_document_ids(
        db, user_id, {source for _, sources in provenance for source in sources or ()}
    )
    return [
        (message, sources if sources is not None and sources <= allowed else None)
        for message, sources in provenance
    ]


async def read_visible_messages(
    db: AsyncSession, user_id: str, messages: list[Message]
) -> list[MessageRead]:
    """Redact unavailable messages in the response without modifying stored data."""
    return [
        MessageRead(
            id=message.id,
            role=message.role,
            content=HIDDEN_MESSAGE,
            abstained=True,
            created_at=message.created_at,
        )
        if sources is None and not (
            index == 0 and message.role == MessageRole.USER.value
            and message.source_document_ids is None
        )
        else MessageRead.model_validate(message)
        for index, (message, sources) in enumerate(await _message_access(db, user_id, messages))
    ]


async def list_user_conversations(
    db: AsyncSession,
    user: User,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Conversation], int]:
    """List conversations strictly owned by the authenticated user."""
    total_stmt = select(func.count(Conversation.id)).where(Conversation.user_id == user.id)
    total = int((await db.execute(total_stmt)).scalar_one())

    stmt = (
        select(Conversation)
        .where(Conversation.user_id == user.id)
        .order_by(Conversation.updated_at.desc())
        .limit(limit)
        .offset(offset)
    )
    items = list((await db.execute(stmt)).scalars().all())
    return items, total


async def create_user_conversation(
    db: AsyncSession,
    user: User,
    *,
    title: str,
) -> Conversation:
    """Create a conversation owned by the authenticated user."""
    conversation = Conversation(
        user_id=user.id,
        title=title.strip() or DEFAULT_CONVERSATION_TITLE,
    )
    db.add(conversation)
    await db.commit()
    await db.refresh(conversation)
    return conversation


async def get_user_conversation(
    db: AsyncSession,
    user: User,
    conversation_id: str,
) -> Conversation:
    """Fetch a conversation with messages ONLY if owned by the authenticated user."""
    stmt = (
        select(Conversation)
        .options(selectinload(Conversation.messages))
        .where(Conversation.id == conversation_id, Conversation.user_id == user.id)
    )
    conversation = (await db.execute(stmt)).scalar_one_or_none()
    if conversation is None:
        raise NotFoundError("Conversation not found")
    return conversation


async def delete_user_conversation(
    db: AsyncSession,
    user: User,
    conversation_id: str,
) -> None:
    """Delete a conversation ONLY if owned by the authenticated user."""
    stmt = select(Conversation).where(
        Conversation.id == conversation_id, Conversation.user_id == user.id
    )
    conversation = (await db.execute(stmt)).scalar_one_or_none()
    if conversation is None:
        raise NotFoundError("Conversation not found")
    await db.delete(conversation)
    await db.commit()


async def start_conversation_with_message(
    *,
    db: AsyncSession,
    user: User,
    pipeline: RAGPipeline,
    content: str,
) -> TurnResult:
    """Run RAG first, then atomically persist a new conversation and both messages.

    If RAG or LLM generation fails, nothing is committed to SQLite so no empty
    conversation or orphaned user message is left behind.
    """
    cleaned = content.strip()
    if not cleaned:
        raise AppError("Message content cannot be empty.", code="validation_error")

    # Capture scalars before releasing the read transaction so expired ORM attributes
    # are never lazy-loaded across the async boundary.
    user_id = user.id
    user_role = UserRole(user.role)
    await db.rollback()

    rag_answer = await pipeline.answer_question(
        question=cleaned,
        user_role=user_role,
        authorize=partial(check_prompt_documents, db, user_id),
    )

    now = datetime.now(UTC)
    conversation = Conversation(
        user_id=user_id,
        title=_derive_conversation_title(cleaned),
        created_at=now,
        updated_at=now + timedelta(milliseconds=1),
    )
    db.add(conversation)
    await db.flush()

    user_msg = Message(
        conversation_id=conversation.id,
        role=MessageRole.USER.value,
        content=cleaned,
        citations_json=None,
        source_document_ids=[],
        abstained=False,
        created_at=now,
    )
    assistant_msg = Message(
        conversation_id=conversation.id,
        role=MessageRole.ASSISTANT.value,
        content=rag_answer.answer,
        citations_json=_serialize_citations(rag_answer),
        source_document_ids=sorted(rag_answer.source_document_ids),
        abstained=rag_answer.abstained,
        created_at=now + timedelta(milliseconds=1),
    )
    db.add_all([user_msg, assistant_msg])
    await db.commit()
    await db.refresh(conversation)
    await db.refresh(user_msg)
    await db.refresh(assistant_msg)

    return TurnResult(
        conversation=conversation,
        user_message=user_msg,
        assistant_message=assistant_msg,
        retrieved_count=rag_answer.retrieved_count,
        model_used=rag_answer.model_used,
    )


async def send_conversation_message(
    *,
    db: AsyncSession,
    user: User,
    pipeline: RAGPipeline,
    conversation_id: str,
    content: str,
) -> TurnResult:
    """Run role-filtered RAG using recent conversation context, then persist both messages.

    DB persistence runs ONLY after RAG/LLM succeeds so failed turns never pollute history.
    """
    cleaned = content.strip()
    if not cleaned:
        raise AppError("Message content cannot be empty.", code="validation_error")

    user_id = user.id
    user_role = UserRole(user.role)
    conversation = await get_user_conversation(db, user, conversation_id)
    prior_history: list[tuple[str, str]] = []
    history_sources: set[str] = set()
    visible = await _message_access(db, user_id, conversation.messages[-6:])
    for msg, sources in reversed(visible):
        if sources is None:
            break
        prior_history.append((msg.role, msg.content))
        history_sources.update(sources)
    prior_history.reverse()
    was_empty = len(conversation.messages) == 0
    # Release read transaction before awaiting external LLM/RAG network call
    await db.rollback()

    rag_answer = await pipeline.answer_question(
        question=cleaned,
        user_role=user_role,
        history=prior_history if prior_history else None,
        history_document_ids=frozenset(history_sources),
        authorize=partial(check_prompt_documents, db, user_id),
    )

    stmt = select(Conversation).where(
        Conversation.id == conversation_id, Conversation.user_id == user_id
    )
    refetched = (await db.execute(stmt)).scalar_one_or_none()
    if refetched is None:
        raise NotFoundError("Conversation not found")

    now = datetime.now(UTC)
    user_msg = Message(
        conversation_id=refetched.id,
        role=MessageRole.USER.value,
        content=cleaned,
        citations_json=None,
        source_document_ids=sorted(history_sources),
        abstained=False,
        created_at=now,
    )
    assistant_msg = Message(
        conversation_id=refetched.id,
        role=MessageRole.ASSISTANT.value,
        content=rag_answer.answer,
        citations_json=_serialize_citations(rag_answer),
        source_document_ids=sorted(rag_answer.source_document_ids),
        abstained=rag_answer.abstained,
        created_at=now + timedelta(milliseconds=1),
    )
    if was_empty and refetched.title == DEFAULT_CONVERSATION_TITLE:
        refetched.title = _derive_conversation_title(cleaned)
    refetched.updated_at = now + timedelta(milliseconds=1)

    db.add_all([user_msg, assistant_msg])
    await db.commit()
    await db.refresh(refetched)
    await db.refresh(user_msg)
    await db.refresh(assistant_msg)

    return TurnResult(
        conversation=refetched,
        user_message=user_msg,
        assistant_message=assistant_msg,
        retrieved_count=rag_answer.retrieved_count,
        model_used=rag_answer.model_used,
    )
