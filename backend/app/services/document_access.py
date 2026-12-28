"""Authoritative access checks for Knowledge evidence and saved transcripts."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document
from app.models.enums import DocumentStatus, UserRole
from app.models.user import User


async def accessible_document_ids(
    db: AsyncSession, user_id: str, document_ids: set[str]
) -> set[str]:
    """Only a current, active user can access an indexed document with a matching ACL."""
    if not document_ids:
        return set()
    # Query scalar fields directly so the session identity map cannot return a stale role.
    stmt = (
        select(Document.id, Document.allowed_roles, User.role)
        .join(User, (User.id == user_id) & User.is_active.is_(True))
        .where(Document.id.in_(document_ids), Document.status == DocumentStatus.INDEXED.value)
    )
    return {
        document_id
        for document_id, roles, role in (await db.execute(stmt)).all()
        if isinstance(roles, list) and (role == UserRole.ADMIN.value or role in roles)
    }


async def check_prompt_documents(
    db: AsyncSession, user_id: str, document_ids: set[str]
) -> set[str]:
    """Release the read transaction before external work or subsequent checks."""
    try:
        return await accessible_document_ids(db, user_id, document_ids)
    finally:
        await db.rollback()
