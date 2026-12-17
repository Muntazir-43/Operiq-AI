"""User-scoped conversation persistence and atomic RAG turn execution service."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppError, NotFoundError
from app.models.conversation import Conversation, Message
from app.models.enums import MessageRole, UserRole
from app.models.user import User
from app.rag.pipeline import RAGAnswer, RAGPipeline

DEFAULT_CONVERSATION_TITLE = "New Conversation"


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
        abstained=False,
        created_at=now,
    )
    assistant_msg = Message(
        conversation_id=conversation.id,
        role=MessageRole.ASSISTANT.value,
        content=rag_answer.answer,
        citations_json=_serialize_citations(rag_answer),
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
    prior_history = [(msg.role, msg.content) for msg in conversation.messages[-6:]]
    was_empty = len(conversation.messages) == 0
    # Release read transaction before awaiting external LLM/RAG network call
    await db.rollback()

    rag_answer = await pipeline.answer_question(
        question=cleaned,
        user_role=user_role,
        history=prior_history if prior_history else None,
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
        abstained=False,
        created_at=now,
    )
    assistant_msg = Message(
        conversation_id=refetched.id,
        role=MessageRole.ASSISTANT.value,
        content=rag_answer.answer,
        citations_json=_serialize_citations(rag_answer),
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
