"""Domain enumerations shared across ORM models, schemas, and RBAC guards."""

from enum import StrEnum


class UserRole(StrEnum):
    EMPLOYEE = "employee"
    SUPPORT_AGENT = "support_agent"
    MANAGER = "manager"
    ADMIN = "admin"


class DocumentType(StrEnum):
    PDF = "pdf"
    DOCX = "docx"
    TXT = "txt"


class DocumentStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    INDEXED = "indexed"
    FAILED = "failed"
    DELETING = "deleting"
    DELETE_FAILED = "delete_failed"


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class TicketStatus(StrEnum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    CLOSED = "closed"


class TicketPriority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class TicketCategory(StrEnum):
    IT_ACCESS = "it_access"
    HR_PAYROLL = "hr_payroll"
    BILLING = "billing"
    BUG = "bug"
    GENERAL = "general"
