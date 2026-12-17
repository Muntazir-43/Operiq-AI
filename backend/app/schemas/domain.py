"""Read schemas for RBAC-protected domain and Manager Overview endpoints."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.schemas.ticket import TicketListResponse, TicketRead

__all__ = [
    "AgentWorkloadRead",
    "DistributionBucketRead",
    "DocumentListResponse",
    "DocumentRead",
    "OverviewMetricsRead",
    "TicketListResponse",
    "TicketRead",
]


class DocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    original_filename: str
    file_type: str
    file_size_bytes: int
    allowed_roles: list[str]
    status: str
    chunk_count: int
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class DocumentListResponse(BaseModel):
    items: list[DocumentRead]
    total: int


class DistributionBucketRead(BaseModel):
    """Named count bucket for status, priority, or category distributions."""

    key: str
    label: str
    count: int


class AgentWorkloadRead(BaseModel):
    """Per-assignee ticket breakdown calculated from live SQLite records."""

    assignee_id: str | None
    assignee_name: str
    assignee_role: str | None
    open_count: int
    in_progress_count: int
    resolved_count: int
    closed_count: int
    total_count: int


class OverviewMetricsRead(BaseModel):
    """Operational dashboard aggregates computed from live SQLite tables."""

    total_tickets: int
    open_tickets: int
    in_progress_tickets: int
    resolved_tickets: int
    closed_tickets: int
    high_priority_tickets: int
    urgent_tickets: int
    unassigned_tickets: int
    indexed_documents: int
    range_days: int | None = None
    status_distribution: list[DistributionBucketRead]
    priority_distribution: list[DistributionBucketRead]
    agent_workload: list[AgentWorkloadRead]
    attention_tickets: list[TicketRead]
    recent_tickets: list[TicketRead]
