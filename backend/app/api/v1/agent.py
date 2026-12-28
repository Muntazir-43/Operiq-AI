"""Opt-in, stateless agent API for authorized synthetic data."""

from fastapi import APIRouter, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.runner import AgentRunner, agent_available
from app.api.deps import (
    CsrfProtected,
    CurrentUser,
    DbSession,
    EmbedderDep,
    SettingsDep,
    VectorStoreDep,
)
from app.core.errors import NotFoundError
from app.models.enums import UserRole
from app.rag.retriever import RAGRetriever
from app.schemas.agent import AgentQueryRequest, AgentQueryResponse

router = APIRouter(prefix="/agent", tags=["agent"])


@router.post("/query", response_model=AgentQueryResponse, dependencies=[CsrfProtected])
async def query_agent(
    body: AgentQueryRequest,
    request: Request,
    response: Response,
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    embedder: EmbedderDep,
    vector_store: VectorStoreDep,
) -> AgentQueryResponse:
    if not agent_available(settings):
        raise NotFoundError("Agent mode is unavailable.")
    response.headers["Cache-Control"] = "no-store"
    user_id, role = user.id, UserRole(user.role)
    await db.rollback()
    runner: AgentRunner = request.app.state.agent_runner
    sessions: async_sessionmaker[AsyncSession] = request.app.state.session_factory
    return await runner.query(
        question=body.question,
        user_id=user_id,
        role=role,
        sessions=sessions,
        retriever=RAGRetriever(
            embedder=embedder,
            vector_store=vector_store,
            top_k=settings.rag_top_k,
            relevance_threshold=settings.rag_relevance_threshold,
        ),
    )
