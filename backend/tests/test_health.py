"""Baseline health, OpenAPI, and error-envelope integration tests."""

import sqlite3
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from alembic.config import Config
from asgi_lifespan import LifespanManager
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession

from alembic import command
from app.api import health
from app.core.config import Settings, get_settings
from app.main import create_app


@pytest.fixture
async def uninitialized_app(test_settings: Settings) -> AsyncIterator[FastAPI]:
    app = create_app(settings=test_settings)
    async with LifespanManager(app):
        yield app


@pytest.fixture
async def uninitialized_client(uninitialized_app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=uninitialized_app),
        base_url="http://localhost:3000",
    ) as client:
        yield client


@pytest.fixture
def migrated_database(test_settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    backend = Path(__file__).resolve().parents[1]
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    with monkeypatch.context() as migration_env:
        migration_env.setenv("APP_ENV", "test")
        migration_env.setenv("DATABASE_URL", test_settings.database_url)
        get_settings.cache_clear()
        try:
            command.upgrade(config, "head")
        finally:
            get_settings.cache_clear()


@pytest.mark.asyncio
async def test_health_live_returns_ok(client: AsyncClient) -> None:
    response = await client.get("/health/live")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "Operiq AI"
    assert "x-request-id" in response.headers
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.asyncio
async def test_health_ready_verifies_sqlite_and_chroma(client: AsyncClient) -> None:
    response = await client.get("/health/ready")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["checks"]["sqlite"] == "ok"
    assert payload["checks"]["chroma"] == "ok"


async def test_health_ready_accepts_alembic_migrated_database(
    migrated_database: None,
    uninitialized_client: AsyncClient,
) -> None:
    response = await uninitialized_client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"sqlite": "ok", "chroma": "ok"}}


async def test_health_ready_rejects_empty_database_without_creating_tables(
    uninitialized_client: AsyncClient,
    uninitialized_app: FastAPI,
) -> None:
    response = await uninitialized_client.get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {
        "status": "degraded",
        "checks": {"sqlite": "error", "chroma": "ok"},
    }
    async with uninitialized_app.state.engine.connect() as connection:
        tables = await connection.execute(
            text("SELECT name FROM sqlite_master WHERE type = 'table'")
        )
        assert tables.scalars().all() == []


@pytest.mark.parametrize(
    "ddl", ["DROP TABLE tickets", "ALTER TABLE tickets DROP COLUMN ai_summary"]
)
async def test_health_ready_rejects_incomplete_database(
    client: AsyncClient,
    db_session: AsyncSession,
    ddl: str,
) -> None:
    await db_session.execute(text(ddl))
    await db_session.commit()

    response = await client.get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {
        "status": "degraded",
        "checks": {"sqlite": "error", "chroma": "ok"},
    }


async def test_database_connectivity_failure_degrades_readiness_only(
    uninitialized_client: AsyncClient,
    uninitialized_app: FastAPI,
) -> None:
    def fail_connect(*_args: object) -> None:
        raise sqlite3.OperationalError("test connection failure")

    engine = uninitialized_app.state.engine.sync_engine
    event.listen(engine, "do_connect", fail_connect)
    try:
        response = await uninitialized_client.get("/health/ready")
        assert response.status_code == 503
        assert response.json() == {
            "status": "degraded",
            "checks": {"sqlite": "error", "chroma": "ok"},
        }
        assert (await uninitialized_client.get("/health/live")).status_code == 200
    finally:
        event.remove(engine, "do_connect", fail_connect)


async def test_chroma_failure_degrades_readiness_only(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_heartbeat(_persist_dir: str) -> bool:
        raise RuntimeError("test heartbeat failure")

    monkeypatch.setattr(health, "_check_chroma_heartbeat", fail_heartbeat)
    response = await client.get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {
        "status": "degraded",
        "checks": {"sqlite": "ok", "chroma": "error"},
    }
    assert (await client.get("/health/live")).status_code == 200


@pytest.mark.asyncio
async def test_system_status_hides_secrets(client: AsyncClient) -> None:
    response = await client.get("/api/v1/system/status")
    assert response.status_code == 200
    payload = response.json()
    assert payload["app_name"] == "Operiq AI"
    assert payload["environment"] == "test"
    assert payload["llm_configured"] is True
    assert "llm_api_key" not in payload
    assert "jwt_secret_key" not in payload


@pytest.mark.asyncio
async def test_openapi_schema_is_valid(client: AsyncClient) -> None:
    response = await client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert "/health/live" in schema["paths"]
    assert "/health/ready" in schema["paths"]
    assert "/api/v1/system/status" in schema["paths"]


@pytest.mark.asyncio
async def test_not_found_returns_consistent_error_envelope(client: AsyncClient) -> None:
    response = await client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    payload = response.json()
    assert "error" in payload
    assert payload["error"]["code"] == "http_error"
    assert payload["error"]["request_id"]
