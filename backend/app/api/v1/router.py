"""API v1 router aggregation and system status endpoint."""

from fastapi import APIRouter
from pydantic import BaseModel

from app.agent.runner import agent_available
from app.api.deps import SettingsDep
from app.api.v1.agent import router as agent_router
from app.api.v1.auth import router as auth_router
from app.api.v1.conversations import router as conversations_router
from app.api.v1.documents import router as documents_router
from app.api.v1.overview import router as overview_router
from app.api.v1.rag import router as rag_router
from app.api.v1.tickets import router as tickets_router

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(auth_router)
api_v1_router.include_router(conversations_router)
api_v1_router.include_router(documents_router)
api_v1_router.include_router(tickets_router)
api_v1_router.include_router(overview_router)
api_v1_router.include_router(rag_router)
api_v1_router.include_router(agent_router)


class SystemStatusResponse(BaseModel):
    app_name: str
    version: str
    environment: str
    llm_configured: bool
    llm_model: str
    embedding_model: str
    agent_enabled: bool


@api_v1_router.get(
    "/system/status",
    response_model=SystemStatusResponse,
    tags=["system"],
    summary="Public non-sensitive backend system status",
)
async def system_status(settings: SettingsDep) -> SystemStatusResponse:
    """Expose safe non-secret runtime metadata for frontend connectivity checks."""
    return SystemStatusResponse(
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        llm_configured=settings.llm_configured,
        llm_model=settings.llm_model,
        embedding_model=settings.embedding_model,
        agent_enabled=agent_available(settings),
    )
