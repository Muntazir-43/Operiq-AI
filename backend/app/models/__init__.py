"""Export all ORM models so Alembic Base.metadata discovers every table."""

from app.models.conversation import Conversation, Message
from app.models.document import Document
from app.models.enums import (
    DocumentStatus,
    DocumentType,
    MessageRole,
    TicketCategory,
    TicketPriority,
    TicketStatus,
    UserRole,
)
from app.models.ticket import Ticket
from app.models.user import User

__all__ = [
    "Conversation",
    "Document",
    "DocumentStatus",
    "DocumentType",
    "Message",
    "MessageRole",
    "Ticket",
    "TicketCategory",
    "TicketPriority",
    "TicketStatus",
    "User",
    "UserRole",
]
