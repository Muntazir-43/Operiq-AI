"""Manager Overview metrics endpoint (Manager and Administrator only)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import DbSession, require_roles
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.domain import OverviewMetricsRead
from app.services import overview_service

router = APIRouter(prefix="/overview", tags=["overview"])

OverviewAuthorizedUser = Annotated[
    User,
    Depends(require_roles(UserRole.MANAGER, UserRole.ADMIN)),
]


@router.get(
    "/metrics",
    response_model=OverviewMetricsRead,
    summary="Compute live ticket and knowledge-base metrics (Manager & Administrator)",
)
async def get_overview_metrics(
    _user: OverviewAuthorizedUser,
    db: DbSession,
    days: int | None = Query(
        default=None,
        ge=1,
        le=365,
        description="Optional rolling window in days applied to ticket creation timestamps.",
    ),
) -> OverviewMetricsRead:
    return await overview_service.compute_overview_metrics(db, days=days)
