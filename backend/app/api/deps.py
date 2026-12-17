"""Shared FastAPI Annotated dependencies for DB, Auth, CSRF, and RBAC."""

from collections.abc import Callable, Coroutine
from typing import Annotated, Any
from urllib.parse import urlparse

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AuthenticationError, AuthorizationError
from app.core.security import decode_access_token, verify_csrf_tokens
from app.db.session import get_db_session
from app.models.enums import UserRole
from app.models.user import User
from app.rag.embedding_service import Embedder
from app.rag.llm_service import LLMProvider
from app.rag.pipeline import RAGPipeline
from app.rag.retriever import RAGRetriever
from app.rag.vector_store import VectorStore


def get_app_settings(request: Request) -> Settings:
    """Return the active Settings instance attached to the FastAPI app state."""
    settings: Settings = request.app.state.settings
    return settings


DbSession = Annotated[AsyncSession, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_app_settings)]


def get_embedder(request: Request) -> Embedder:
    embedder: Embedder = request.app.state.embedder
    return embedder


def get_vector_store(request: Request) -> VectorStore:
    store: VectorStore = request.app.state.vector_store
    return store


def get_llm_provider(request: Request) -> LLMProvider:
    llm: LLMProvider = request.app.state.llm_provider
    return llm


def get_rag_pipeline(
    settings: SettingsDep,
    embedder: Annotated[Embedder, Depends(get_embedder)],
    vector_store: Annotated[VectorStore, Depends(get_vector_store)],
    llm: Annotated[LLMProvider, Depends(get_llm_provider)],
) -> RAGPipeline:
    retriever = RAGRetriever(
        embedder=embedder,
        vector_store=vector_store,
        top_k=settings.rag_top_k,
        relevance_threshold=settings.rag_relevance_threshold,
    )
    return RAGPipeline(retriever=retriever, llm=llm)


EmbedderDep = Annotated[Embedder, Depends(get_embedder)]
VectorStoreDep = Annotated[VectorStore, Depends(get_vector_store)]
LlmProviderDep = Annotated[LLMProvider, Depends(get_llm_provider)]
RagPipelineDep = Annotated[RAGPipeline, Depends(get_rag_pipeline)]


def _extract_origin(request: Request) -> str | None:
    origin = request.headers.get("origin")
    if origin:
        return origin.rstrip("/")
    referer = request.headers.get("referer")
    if referer:
        parsed = urlparse(referer)
        if parsed.scheme and parsed.netloc:
            return f"{parsed.scheme}://{parsed.netloc}"
    return None


def verify_origin_allowed(request: Request, settings: Settings) -> None:
    """Reject state-changing requests whose Origin/Referer is not allow-listed."""
    origin = _extract_origin(request)
    if origin is None:
        return
    allowed = {o.rstrip("/") for o in settings.cors_origins_list}
    if origin not in allowed:
        raise AuthorizationError("Request origin is not permitted")


async def require_csrf(request: Request, settings: SettingsDep) -> None:
    """Enforce double-submit CSRF token and Origin validation on state-changing routes."""
    verify_origin_allowed(request, settings)
    cookie_token = request.cookies.get(settings.csrf_cookie_name)
    header_token = request.headers.get("X-CSRF-Token")
    if not verify_csrf_tokens(cookie_token, header_token):
        raise AuthorizationError("Invalid or missing CSRF token")


async def get_current_user(
    request: Request,
    db: DbSession,
    settings: SettingsDep,
) -> User:
    """Validate HttpOnly JWT session cookie and load the active user from SQLite."""
    token = request.cookies.get(settings.cookie_name)
    if not token:
        raise AuthenticationError("Authentication required")

    payload = decode_access_token(token, settings)
    if payload is None:
        raise AuthenticationError("Invalid or expired session")

    result = await db.execute(select(User).where(User.id == payload.user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise AuthenticationError("Invalid session user")
    if not user.is_active:
        raise AuthorizationError("Account is inactive")

    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
CsrfProtected = Depends(require_csrf)


def require_roles(
    *allowed_roles: UserRole,
) -> Callable[..., Coroutine[Any, Any, User]]:
    """Build a FastAPI dependency that enforces authoritative backend RBAC roles."""
    allowed_values = {role.value for role in allowed_roles}

    async def _role_checker(current_user: CurrentUser) -> User:
        if current_user.role not in allowed_values:
            raise AuthorizationError("Insufficient permissions for this resource")
        return current_user

    return _role_checker
