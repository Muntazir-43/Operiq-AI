"""Manager Overview live operational metrics aggregation service."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.document import Document
from app.models.enums import DocumentStatus, TicketPriority, TicketStatus
from app.models.ticket import Ticket
from app.models.user import User
from app.schemas.domain import (
    AgentWorkloadRead,
    DistributionBucketRead,
    OverviewMetricsRead,
)
from app.services.ticket_service import ASSIGNABLE_ROLES, serialize_ticket

STATUS_ORDER: tuple[tuple[str, str], ...] = (
    (TicketStatus.OPEN.value, "Open"),
    (TicketStatus.IN_PROGRESS.value, "In Progress"),
    (TicketStatus.RESOLVED.value, "Resolved"),
    (TicketStatus.CLOSED.value, "Closed"),
)

PRIORITY_ORDER: tuple[tuple[str, str], ...] = (
    (TicketPriority.URGENT.value, "Urgent"),
    (TicketPriority.HIGH.value, "High"),
    (TicketPriority.MEDIUM.value, "Medium"),
    (TicketPriority.LOW.value, "Low"),
)


async def compute_overview_metrics(
    db: AsyncSession,
    *,
    days: int | None = None,
) -> OverviewMetricsRead:
    """Compute all Manager Overview metrics directly from live SQLite records.

    When ``days`` is supplied, ticket totals, distributions, workload, attention queue,
    and recent activity are all filtered to tickets created within the last ``days`` days.
    """
    date_filter = []
    if days is not None:
        cutoff = datetime.now(UTC) - timedelta(days=days)
        date_filter.append(Ticket.created_at >= cutoff)

    # 1. Status distribution via SQL GROUP BY
    status_stmt = select(Ticket.status, func.count(Ticket.id)).group_by(Ticket.status)
    if date_filter:
        status_stmt = status_stmt.where(*date_filter)
    status_counts = {
        str(row[0]): int(row[1]) for row in (await db.execute(status_stmt)).all()
    }

    open_tickets = status_counts.get(TicketStatus.OPEN.value, 0)
    in_progress_tickets = status_counts.get(TicketStatus.IN_PROGRESS.value, 0)
    resolved_tickets = status_counts.get(TicketStatus.RESOLVED.value, 0)
    closed_tickets = status_counts.get(TicketStatus.CLOSED.value, 0)
    total_tickets = open_tickets + in_progress_tickets + resolved_tickets + closed_tickets

    status_distribution = [
        DistributionBucketRead(key=key, label=label, count=status_counts.get(key, 0))
        for key, label in STATUS_ORDER
    ]

    # 2. Priority distribution via SQL GROUP BY
    priority_stmt = select(Ticket.priority, func.count(Ticket.id)).group_by(Ticket.priority)
    if date_filter:
        priority_stmt = priority_stmt.where(*date_filter)
    priority_counts = {
        str(row[0]): int(row[1]) for row in (await db.execute(priority_stmt)).all()
    }

    urgent_tickets = priority_counts.get(TicketPriority.URGENT.value, 0)
    high_only = priority_counts.get(TicketPriority.HIGH.value, 0)
    high_priority_tickets = urgent_tickets + high_only

    priority_distribution = [
        DistributionBucketRead(key=key, label=label, count=priority_counts.get(key, 0))
        for key, label in PRIORITY_ORDER
    ]

    # 3. Indexed Knowledge Base document count (global operational count)
    indexed_documents = int(
        (
            await db.execute(
                select(func.count(Document.id)).where(
                    Document.status == DocumentStatus.INDEXED.value
                )
            )
        ).scalar_one()
    )

    # 4. Agent workload breakdown via SQL GROUP BY (assignee_id, status)
    workload_stmt = select(
        Ticket.assignee_id, Ticket.status, func.count(Ticket.id)
    ).group_by(Ticket.assignee_id, Ticket.status)
    if date_filter:
        workload_stmt = workload_stmt.where(*date_filter)
    workload_rows = (await db.execute(workload_stmt)).all()

    counts_by_assignee: dict[str | None, dict[str, int]] = {}
    for assignee_id, status_val, count_val in workload_rows:
        bucket = counts_by_assignee.setdefault(assignee_id, {})
        bucket[str(status_val)] = int(count_val)

    unassigned_tickets = sum(counts_by_assignee.get(None, {}).values())

    staff_users = list(
        (
            await db.execute(
                select(User)
                .where(User.is_active.is_(True), User.role.in_(ASSIGNABLE_ROLES))
                .order_by(User.full_name.asc())
            )
        )
        .scalars()
        .all()
    )

    agent_workload: list[AgentWorkloadRead] = []
    if total_tickets > 0:
        for staff in staff_users:
            staff_counts = counts_by_assignee.get(staff.id, {})
            o_cnt = staff_counts.get(TicketStatus.OPEN.value, 0)
            ip_cnt = staff_counts.get(TicketStatus.IN_PROGRESS.value, 0)
            r_cnt = staff_counts.get(TicketStatus.RESOLVED.value, 0)
            c_cnt = staff_counts.get(TicketStatus.CLOSED.value, 0)
            agent_workload.append(
                AgentWorkloadRead(
                    assignee_id=staff.id,
                    assignee_name=staff.full_name,
                    assignee_role=staff.role,
                    open_count=o_cnt,
                    in_progress_count=ip_cnt,
                    resolved_count=r_cnt,
                    closed_count=c_cnt,
                    total_count=o_cnt + ip_cnt + r_cnt + c_cnt,
                )
            )

        if None in counts_by_assignee:
            u_counts = counts_by_assignee[None]
            o_cnt = u_counts.get(TicketStatus.OPEN.value, 0)
            ip_cnt = u_counts.get(TicketStatus.IN_PROGRESS.value, 0)
            r_cnt = u_counts.get(TicketStatus.RESOLVED.value, 0)
            c_cnt = u_counts.get(TicketStatus.CLOSED.value, 0)
            agent_workload.append(
                AgentWorkloadRead(
                    assignee_id=None,
                    assignee_name="Unassigned",
                    assignee_role=None,
                    open_count=o_cnt,
                    in_progress_count=ip_cnt,
                    resolved_count=r_cnt,
                    closed_count=c_cnt,
                    total_count=o_cnt + ip_cnt + r_cnt + c_cnt,
                )
            )

    # 6. Attention queue: active (open / in_progress) urgent & high-priority tickets
    priority_rank = case(
        (Ticket.priority == TicketPriority.URGENT.value, 0),
        (Ticket.priority == TicketPriority.HIGH.value, 1),
        else_=2,
    )
    attention_stmt = (
        select(Ticket)
        .options(selectinload(Ticket.assignee))
        .where(
            Ticket.status.in_([TicketStatus.OPEN.value, TicketStatus.IN_PROGRESS.value]),
            Ticket.priority.in_([TicketPriority.URGENT.value, TicketPriority.HIGH.value]),
        )
        .order_by(priority_rank.asc(), Ticket.updated_at.desc())
        .limit(5)
    )
    if date_filter:
        attention_stmt = attention_stmt.where(*date_filter)
    attention_rows = list((await db.execute(attention_stmt)).scalars().all())

    # 7. Recent ticket activity (latest 5 updated tickets in window)
    recent_stmt = (
        select(Ticket)
        .options(selectinload(Ticket.assignee))
        .order_by(Ticket.updated_at.desc(), Ticket.created_at.desc())
        .limit(5)
    )
    if date_filter:
        recent_stmt = recent_stmt.where(*date_filter)
    recent_rows = list((await db.execute(recent_stmt)).scalars().all())

    return OverviewMetricsRead(
        total_tickets=total_tickets,
        open_tickets=open_tickets,
        in_progress_tickets=in_progress_tickets,
        resolved_tickets=resolved_tickets,
        closed_tickets=closed_tickets,
        high_priority_tickets=high_priority_tickets,
        urgent_tickets=urgent_tickets,
        unassigned_tickets=unassigned_tickets,
        indexed_documents=indexed_documents,
        range_days=days,
        status_distribution=status_distribution,
        priority_distribution=priority_distribution,
        agent_workload=agent_workload,
        attention_tickets=[serialize_ticket(t) for t in attention_rows],
        recent_tickets=[serialize_ticket(t) for t in recent_rows],
    )
