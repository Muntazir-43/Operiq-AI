"""FastAPI application factory, lifespan management, and ASGI middleware."""

import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.agent.runner import AgentRunner, agent_available
from app.api.health import router as health_router
from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, request_id_ctx
from app.core.rate_limit import LoginRateLimiter
from app.db.session import create_engine_and_sessionmaker
from app.rag.embedding_service import FastEmbedService
from app.rag.llm_service import OpenAICompatibleLLMService
from app.rag.vector_store import ChromaVectorStore

logger = logging.getLogger(__name__)


class RequestIdLoggingMiddleware:
    """Pure ASGI middleware attaching X-Request-ID and structured access logs."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        incoming_id = headers.get(b"x-request-id", b"").decode("latin-1").strip()
        req_id = incoming_id[:64] if incoming_id else uuid.uuid4().hex[:12]
        token = request_id_ctx.set(req_id)

        start = time.perf_counter()
        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                raw_headers: list[tuple[bytes, bytes]] = list(message.get("headers", []))
                raw_headers.append((b"x-request-id", req_id.encode("latin-1")))
                raw_headers.append((b"x-content-type-options", b"nosniff"))
                raw_headers.append((b"x-frame-options", b"DENY"))
                raw_headers.append((b"referrer-policy", b"strict-origin-when-cross-origin"))
                message["headers"] = raw_headers
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            elapsed_ms = (time.perf_counter() - start) * 1000
            method = scope.get("method", "-")
            path = scope.get("path", "-")
            logger.info("%s %s -> %d (%.1fms)", method, path, status_code, elapsed_ms)
            request_id_ctx.reset(token)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    active_settings = settings or get_settings()
    configure_logging(active_settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        active_settings.upload_dir_path.mkdir(parents=True, exist_ok=True)
        active_settings.chroma_dir_path.mkdir(parents=True, exist_ok=True)

        engine, session_factory = create_engine_and_sessionmaker(active_settings.database_url)
        app.state.settings = active_settings
        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.login_rate_limiter = LoginRateLimiter(
            max_attempts=active_settings.login_rate_limit_max_attempts,
            window_seconds=active_settings.login_rate_limit_window_seconds,
            cooldown_seconds=active_settings.login_rate_limit_cooldown_seconds,
        )
        app.state.embedder = FastEmbedService(
            model_name=active_settings.embedding_model,
            cache_dir=active_settings.embedding_cache_dir_path,
        )
        app.state.vector_store = ChromaVectorStore(persist_dir=active_settings.chroma_dir_path)
        llm_service = OpenAICompatibleLLMService(settings=active_settings)
        app.state.llm_provider = llm_service
        if agent_available(active_settings):
            app.state.agent_runner = AgentRunner(active_settings)
        logger.info(
            "Started %s v%s (env=%s)",
            active_settings.app_name,
            active_settings.app_version,
            active_settings.app_env,
        )
        try:
            yield
        finally:
            await llm_service.close()
            await engine.dispose()
            logger.info("Shutdown complete for %s", active_settings.app_name)

    app_kwargs: dict[str, Any] = {
        "title": active_settings.app_name,
        "version": active_settings.app_version,
        "lifespan": lifespan,
    }
    if active_settings.app_env == "production":
        app_kwargs["docs_url"] = None
        app_kwargs["redoc_url"] = None

    app = FastAPI(**app_kwargs)
    app.state.settings = active_settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-CSRF-Token", "X-Request-ID"],
    )
    app.add_middleware(RequestIdLoggingMiddleware)

    register_exception_handlers(app)
    app.include_router(health_router)
    app.include_router(api_v1_router)

    return app


app = create_app()
