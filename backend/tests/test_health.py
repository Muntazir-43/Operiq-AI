"""Baseline health, OpenAPI, and error-envelope integration tests."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_health_live_returns_ok(client: AsyncClient) -> None:
    response = await client.get("/health/live")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "Nexus AI"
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


@pytest.mark.asyncio
async def test_system_status_hides_secrets(client: AsyncClient) -> None:
    response = await client.get("/api/v1/system/status")
    assert response.status_code == 200
    payload = response.json()
    assert payload["app_name"] == "Nexus AI"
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
