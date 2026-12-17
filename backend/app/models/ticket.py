"""Support Ticket ORM model (demonstration operational dataset)."""

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import TicketCategory, TicketPriority, TicketStatus

if TYPE_CHECKING:
    from app.models.user import User


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Ticket(Base):
    """Internal support ticket record."""

    __tablename__ = "tickets"
    __table_args__ = (
        CheckConstraint(
            f"status IN ({', '.join(repr(s.value) for s in TicketStatus)})",
            name="valid_ticket_status",
        ),
        CheckConstraint(
            f"priority IN ({', '.join(repr(p.value) for p in TicketPriority)})",
            name="valid_ticket_priority",
        ),
        CheckConstraint(
            f"category IN ({', '.join(repr(c.value) for c in TicketCategory)})",
            name="valid_ticket_category",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    ticket_key: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=TicketStatus.OPEN.value, index=True
    )
    priority: Mapped[str] = mapped_column(
        String(16), nullable=False, default=TicketPriority.MEDIUM.value, index=True
    )
    category: Mapped[str] = mapped_column(
        String(32), nullable=False, default=TicketCategory.GENERAL.value
    )
    requester_name: Mapped[str] = mapped_column(String(120), nullable=False)
    assignee_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    ai_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    assignee: Mapped["User | None"] = relationship(back_populates="assigned_tickets")
