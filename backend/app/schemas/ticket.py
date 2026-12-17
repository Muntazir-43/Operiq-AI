"""Pydantic schemas for Support Ticket CRUD, assignment, AI summarization, and ticket Q&A."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import TicketCategory, TicketPriority, TicketStatus


class TicketAssigneeOption(BaseModel):
    """Assignable support staff member exposed to ticket-authorized roles."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    full_name: str
    email: str
    role: str


class TicketRead(BaseModel):
    """Serialized support ticket record including optional assignee display metadata."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    ticket_key: str
    title: str
    description: str
    status: str
    priority: str
    category: str
    requester_name: str
    assignee_id: str | None
    assignee_name: str | None = None
    assignee_email: str | None = None
    ai_summary: str | None
    created_at: datetime
    updated_at: datetime


class TicketListResponse(BaseModel):
    """Paginated support ticket list response."""

    items: list[TicketRead]
    total: int
    limit: int
    offset: int


class TicketCreate(BaseModel):
    """Payload to create a new support ticket."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=3, max_length=255)
    description: str = Field(..., min_length=5, max_length=4000)
    priority: TicketPriority = TicketPriority.MEDIUM
    category: TicketCategory = TicketCategory.GENERAL
    requester_name: str = Field(..., min_length=2, max_length=120)
    assignee_id: str | None = None


class TicketUpdate(BaseModel):
    """Partial update payload for support ticket lifecycle management."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=3, max_length=255)
    description: str | None = Field(default=None, min_length=5, max_length=4000)
    status: TicketStatus | None = None
    priority: TicketPriority | None = None
    category: TicketCategory | None = None
    assignee_id: str | None = None


class TicketSummaryResponse(BaseModel):
    """Response returned after generating and persisting an AI ticket summary."""

    ticket: TicketRead
    model_used: str | None = None


class TicketQuestionRequest(BaseModel):
    """Question asked about a specific authorized support ticket."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(..., min_length=2, max_length=1000)


class TicketQuestionResponse(BaseModel):
    """Grounded AI answer about a specific support ticket."""

    ticket_id: str
    ticket_key: str
    answer: str
    model_used: str | None = None
