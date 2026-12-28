"""Idempotent synthetic demonstration support ticket seeder.

Run from backend directory:
    python -m app.db.seed_sample_tickets

All seeded records are explicitly synthetic demonstration data created solely to
exercise Support Ticket workflows and live Manager Overview SQLite aggregates.
"""

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.db.seed import assert_seeding_allowed, seed_demo_users
from app.db.session import create_engine_and_sessionmaker
from app.models.enums import TicketCategory, TicketPriority, TicketStatus
from app.models.ticket import Ticket
from app.models.user import User

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DemoTicketSpec:
    ticket_key: str
    title: str
    description: str
    status: TicketStatus
    priority: TicketPriority
    category: TicketCategory
    requester_name: str
    assignee_email: str | None
    created_days_ago: int
    updated_hours_ago: int


DEMO_TICKETS: tuple[DemoTicketSpec, ...] = (
    DemoTicketSpec(
        ticket_key="NX-101",
        title="VPN MFA token locked after device replacement [Synthetic Demo]",
        description=(
            "Requester replaced their company-issued mobile phone this morning and cannot "
            "complete multi-factor authentication for the corporate VPN. They need a "
            "temporary MFA reset verified through the IT helpdesk identity check so they "
            "can access production release documentation before 2:00 PM."
        ),
        status=TicketStatus.OPEN,
        priority=TicketPriority.URGENT,
        category=TicketCategory.IT_ACCESS,
        requester_name="Tariq Mehmood (Demo)",
        assignee_email="support@operiq.example.com",
        created_days_ago=1,
        updated_hours_ago=2,
    ),
    DemoTicketSpec(
        ticket_key="NX-102",
        title=(
            "Reimbursement portal PDF export returns timeout on multi-currency receipts "
            "[Synthetic Demo]"
        ),
        description=(
            "When submitting a travel expense claim containing both USD and GBP meal "
            "receipts, clicking 'Export Summary PDF' spins for 30 seconds and returns an "
            "HTTP 500 error. Single-currency claims export normally. Three employees in "
            "regional sales reported the same failure ahead of Friday's expense cutoff."
        ),
        status=TicketStatus.IN_PROGRESS,
        priority=TicketPriority.URGENT,
        category=TicketCategory.BUG,
        requester_name="Nadia Farooq (Demo)",
        assignee_email="support@operiq.example.com",
        created_days_ago=2,
        updated_hours_ago=4,
    ),
    DemoTicketSpec(
        ticket_key="NX-103",
        title=(
            "New hire onboarding checklist missing payroll bank verification task "
            "[Synthetic Demo]"
        ),
        description=(
            "Two newly onboarded engineers starting next Monday do not see the direct "
            "deposit bank verification step inside their Day-1 onboarding portal tasks. "
            "HR operations requested an urgent check so first-cycle payroll setup is not "
            "delayed past the Wednesday cutoff."
        ),
        status=TicketStatus.OPEN,
        priority=TicketPriority.HIGH,
        category=TicketCategory.HR_PAYROLL,
        requester_name="Sana Qureshi (Demo)",
        assignee_email=None,
        created_days_ago=3,
        updated_hours_ago=6,
    ),
    DemoTicketSpec(
        ticket_key="NX-104",
        title=(
            "Quarterly vendor SaaS renewal invoice reflects duplicate seat count "
            "[Synthetic Demo]"
        ),
        description=(
            "The Q4 design-tooling renewal invoice lists 42 active seats, whereas IT "
            "directory records show 31 provisioned accounts after recent contractor "
            "offboarding. Finance placed the invoice on hold pending seat reconciliation "
            "and a corrected vendor credit note."
        ),
        status=TicketStatus.IN_PROGRESS,
        priority=TicketPriority.HIGH,
        category=TicketCategory.BILLING,
        requester_name="Kamran Siddiqui (Demo)",
        assignee_email="manager@operiq.example.com",
        created_days_ago=4,
        updated_hours_ago=10,
    ),
    DemoTicketSpec(
        ticket_key="NX-105",
        title=(
            "Read-only reporting workspace access request for operations coordinator "
            "[Synthetic Demo]"
        ),
        description=(
            "Requesting standard read-only access to the weekly operations dashboard "
            "for a newly transferred team coordinator. Line manager approval has been "
            "recorded in the internal request log; no admin or write permissions needed."
        ),
        status=TicketStatus.OPEN,
        priority=TicketPriority.MEDIUM,
        category=TicketCategory.IT_ACCESS,
        requester_name="Farah Javed (Demo)",
        assignee_email=None,
        created_days_ago=5,
        updated_hours_ago=18,
    ),
    DemoTicketSpec(
        ticket_key="NX-106",
        title=(
            "Annual leave carryover balance display discrepancy in HR self-service "
            "[Synthetic Demo]"
        ),
        description=(
            "Employee reported that the HR portal showed 0 carryover days despite having "
            "4 unused annual leave days approved for carryover from last year. Verified "
            "sync job lag and refreshed balance ledger; portal now displays 4 carryover days."
        ),
        status=TicketStatus.RESOLVED,
        priority=TicketPriority.MEDIUM,
        category=TicketCategory.HR_PAYROLL,
        requester_name="Usman Tariq (Demo)",
        assignee_email="support@operiq.example.com",
        created_days_ago=10,
        updated_hours_ago=36,
    ),
    DemoTicketSpec(
        ticket_key="NX-107",
        title=(
            "Conference room display connection guide update for Floor 3 [Synthetic Demo]"
        ),
        description=(
            "Updated the USB-C and wireless casting quick-reference card in Meeting Room "
            "3B after replacing the wall-mounted display controller. Verified audio and "
            "screen sharing across Windows and macOS laptops."
        ),
        status=TicketStatus.RESOLVED,
        priority=TicketPriority.LOW,
        category=TicketCategory.GENERAL,
        requester_name="Zoya Raza (Demo)",
        assignee_email="admin@operiq.example.com",
        created_days_ago=14,
        updated_hours_ago=72,
    ),
    DemoTicketSpec(
        ticket_key="NX-108",
        title="SSO sign-in redirect loop on mobile Safari browser [Synthetic Demo]",
        description=(
            "Several field staff encountered a repeated redirect between the internal "
            "portal login screen and the identity provider on iOS Safari. Root cause was "
            "a stale SameSite cookie attribute on the staging reverse proxy; patched and "
            "verified successful sign-in across three test devices."
        ),
        status=TicketStatus.RESOLVED,
        priority=TicketPriority.HIGH,
        category=TicketCategory.BUG,
        requester_name="Danish Ali (Demo)",
        assignee_email="support@operiq.example.com",
        created_days_ago=18,
        updated_hours_ago=96,
    ),
    DemoTicketSpec(
        ticket_key="NX-109",
        title=(
            "Client dinner receipt category correction for monthly billing close [Synthetic Demo]"
        ),
        description=(
            "Reclassified an approved client dinner receipt from 'Office Supplies' to "
            "'Business Meals' within the daily $65 policy cap prior to monthly accounting "
            "close. Confirmed receipt attachment and manager sign-off."
        ),
        status=TicketStatus.CLOSED,
        priority=TicketPriority.MEDIUM,
        category=TicketCategory.BILLING,
        requester_name="Hira Nadeem (Demo)",
        assignee_email="manager@operiq.example.com",
        created_days_ago=25,
        updated_hours_ago=160,
    ),
    DemoTicketSpec(
        ticket_key="NX-110",
        title="Home-office ergonomics stipend eligibility inquiry [Synthetic Demo]",
        description=(
            "Remote employee completing 90-day probation asked for confirmation of the "
            "ergonomics equipment reimbursement limit and required receipt format. Shared "
            "the Expense Reimbursement Policy reference and closed ticket after confirmation."
        ),
        status=TicketStatus.CLOSED,
        priority=TicketPriority.LOW,
        category=TicketCategory.GENERAL,
        requester_name="Omar Khalid (Demo)",
        assignee_email="admin@operiq.example.com",
        created_days_ago=40,
        updated_hours_ago=360,
    ),
)


async def seed_demo_tickets(session: AsyncSession, settings: Settings) -> list[Ticket]:
    """Create missing synthetic demonstration tickets idempotently.

    Fails closed unless running in an explicitly allowed non-production environment,
    and never modifies or overwrites existing ticket records.
    """
    assert_seeding_allowed(settings)

    await seed_demo_users(session, settings)

    users = list((await session.execute(select(User))).scalars().all())
    user_id_by_email = {u.email: u.id for u in users}

    now = datetime.now(UTC)
    results: list[Ticket] = []
    for spec in DEMO_TICKETS:
        existing = (
            await session.execute(select(Ticket).where(Ticket.ticket_key == spec.ticket_key))
        ).scalar_one_or_none()
        if existing is not None:
            results.append(existing)
            continue

        created_at = now - timedelta(days=spec.created_days_ago)
        updated_at = max(created_at, now - timedelta(hours=spec.updated_hours_ago))
        assignee_id = (
            user_id_by_email.get(spec.assignee_email)
            if spec.assignee_email is not None
            else None
        )

        ticket = Ticket(
            ticket_key=spec.ticket_key,
            title=spec.title,
            description=spec.description,
            status=spec.status.value,
            priority=spec.priority.value,
            category=spec.category.value,
            requester_name=spec.requester_name,
            assignee_id=assignee_id,
            ai_summary=None,
            created_at=created_at,
            updated_at=updated_at,
        )
        session.add(ticket)
        results.append(ticket)

    await session.commit()
    return results


async def _main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    engine, session_factory = create_engine_and_sessionmaker(settings.database_url)
    try:
        async with session_factory() as session:
            tickets = await seed_demo_tickets(session, settings)
            logger.info("Seeded/verified %d synthetic demonstration tickets.", len(tickets))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_main())
