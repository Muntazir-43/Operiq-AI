"""Role-protected Support Ticket CRUD, assignment, and AI assistance endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import CsrfProtected, DbSession, LlmProviderDep, require_roles
from app.models.enums import TicketCategory, TicketPriority, TicketStatus, UserRole
from app.models.user import User
from app.schemas.ticket import (
    TicketAssigneeOption,
    TicketCreate,
    TicketListResponse,
    TicketQuestionRequest,
    TicketQuestionResponse,
    TicketRead,
    TicketSummaryResponse,
    TicketUpdate,
)
from app.services import ticket_service

router = APIRouter(prefix="/tickets", tags=["tickets"])

TicketAuthorizedUser = Annotated[
    User,
    Depends(require_roles(UserRole.SUPPORT_AGENT, UserRole.MANAGER, UserRole.ADMIN)),
]


@router.get(
    "",
    response_model=TicketListResponse,
    summary="Search, filter, and paginate support tickets (Support Agent, Manager, Administrator)",
)
async def list_tickets(
    _user: TicketAuthorizedUser,
    db: DbSession,
    q: str | None = Query(default=None, max_length=200),
    ticket_status: TicketStatus | None = Query(default=None, alias="status"),
    priority: TicketPriority | None = Query(default=None),
    category: TicketCategory | None = Query(default=None),
    assignee_id: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> TicketListResponse:
    items, total = await ticket_service.list_tickets(
        db,
        q=q,
        status=ticket_status,
        priority=priority,
        category=category,
        assignee_id=assignee_id,
        limit=limit,
        offset=offset,
    )
    return TicketListResponse(items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/assignees",
    response_model=list[TicketAssigneeOption],
    summary="List eligible support staff for ticket assignment",
)
async def list_assignees(
    _user: TicketAuthorizedUser,
    db: DbSession,
) -> list[TicketAssigneeOption]:
    return await ticket_service.list_assignable_staff(db)


@router.post(
    "",
    response_model=TicketRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[CsrfProtected],
    summary="Create a new support ticket",
)
async def create_ticket(
    payload: TicketCreate,
    user: TicketAuthorizedUser,
    db: DbSession,
) -> TicketRead:
    return await ticket_service.create_ticket(db, actor=user, payload=payload)


@router.get(
    "/{ticket_id}",
    response_model=TicketRead,
    summary="Get support ticket details by ID",
)
async def get_ticket(
    ticket_id: str,
    _user: TicketAuthorizedUser,
    db: DbSession,
) -> TicketRead:
    return await ticket_service.get_ticket_detail(db, ticket_id)


@router.patch(
    "/{ticket_id}",
    response_model=TicketRead,
    dependencies=[CsrfProtected],
    summary="Update ticket status, priority, metadata, or assignment",
)
async def update_ticket(
    ticket_id: str,
    payload: TicketUpdate,
    user: TicketAuthorizedUser,
    db: DbSession,
) -> TicketRead:
    return await ticket_service.update_ticket(
        db, actor=user, ticket_id=ticket_id, payload=payload
    )


@router.post(
    "/{ticket_id}/summarize",
    response_model=TicketSummaryResponse,
    dependencies=[CsrfProtected],
    summary="Generate and persist a grounded AI summary for an authorized ticket",
)
async def summarize_ticket(
    ticket_id: str,
    _user: TicketAuthorizedUser,
    db: DbSession,
    llm: LlmProviderDep,
) -> TicketSummaryResponse:
    return await ticket_service.summarize_ticket(db, llm=llm, ticket_id=ticket_id)


@router.post(
    "/{ticket_id}/ask",
    response_model=TicketQuestionResponse,
    dependencies=[CsrfProtected],
    summary="Ask a contextual AI question about an authorized support ticket",
)
async def ask_ticket_question(
    ticket_id: str,
    payload: TicketQuestionRequest,
    _user: TicketAuthorizedUser,
    db: DbSession,
    llm: LlmProviderDep,
) -> TicketQuestionResponse:
    return await ticket_service.ask_ticket_question(
        db,
        llm=llm,
        ticket_id=ticket_id,
        question=payload.question,
    )
