"""Health and readiness probe endpoints."""

import asyncio
from typing import Literal

import chromadb
from fastapi import APIRouter, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select

import app.models  # noqa: F401 — register all application tables
from app.api.deps import DbSession, SettingsDep
from app.db.base import Base

router = APIRouter(tags=["health"])


class LiveResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str


class DependencyCheck(BaseModel):
    sqlite: Literal["ok", "error"]
    chroma: Literal["ok", "error"]


class ReadyResponse(BaseModel):
    status: Literal["ok", "degraded"]
    checks: DependencyCheck


def _check_chroma_heartbeat(persist_dir: str) -> bool:
    client = chromadb.PersistentClient(
        path=persist_dir,
        settings=chromadb.config.Settings(anonymized_telemetry=False),
    )
    heartbeat = client.heartbeat()
    return heartbeat > 0


@router.get("/health/live", response_model=LiveResponse, summary="Liveness probe")
async def health_live(settings: SettingsDep) -> LiveResponse:
    """Confirm the backend process is running."""
    return LiveResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
    )


@router.get(
    "/health/ready",
    response_model=ReadyResponse,
    summary="Readiness probe verifying SQLite and ChromaDB",
)
async def health_ready(db: DbSession, settings: SettingsDep) -> JSONResponse:
    """Verify the SQLite application schema and ChromaDB before serving traffic."""
    sqlite_status: Literal["ok", "error"] = "error"
    chroma_status: Literal["ok", "error"] = "error"

    try:
        # Prepare a read of every mapped table and column without fetching any rows.
        for table in Base.metadata.sorted_tables:
            await db.execute(select(table).limit(0))
        sqlite_status = "ok"
    except Exception:
        sqlite_status = "error"

    try:
        settings.chroma_dir_path.mkdir(parents=True, exist_ok=True)
        ok = await asyncio.to_thread(_check_chroma_heartbeat, str(settings.chroma_dir_path))
        if ok:
            chroma_status = "ok"
    except Exception:
        chroma_status = "error"

    all_ok = sqlite_status == "ok" and chroma_status == "ok"
    body = ReadyResponse(
        status="ok" if all_ok else "degraded",
        checks=DependencyCheck(sqlite=sqlite_status, chroma=chroma_status),
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK if all_ok else status.HTTP_503_SERVICE_UNAVAILABLE,
        content=body.model_dump(),
    )
