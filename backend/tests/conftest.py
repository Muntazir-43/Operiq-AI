"""Shared pytest fixtures for backend unit and integration tests."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

import app.models  # noqa: F401
from app.core.config import Settings
from app.db.base import Base
from app.db.seed import seed_demo_users
from app.main import create_app


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    """Create isolated per-test settings backed by temporary SQLite and ChromaDB dirs."""
    db_path = tmp_path / "test_nexus.db"
    upload_dir = tmp_path / "documents"
    chroma_dir = tmp_path / "chroma_db"
    return Settings(
        app_env="test",
        database_url=f"sqlite+aiosqlite:///{db_path.as_posix()}",
        upload_dir=str(upload_dir),
        chroma_persist_dir=str(chroma_dir),
        llm_api_key="test-key-placeholder",
        jwt_secret_key="test-jwt-secret-key-at-least-32-bytes-long-1234",
        demo_seed_password="TestDemoPassword!2026",
    )


@pytest.fixture
async def app_instance(test_settings: Settings):
    """Create a FastAPI app with lifespan active and schema initialized."""
    app = create_app(settings=test_settings)
    async with LifespanManager(app):
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        yield app
    app.dependency_overrides.clear()


@pytest.fixture
async def db_session(app_instance) -> AsyncIterator[AsyncSession]:
    """Yield a direct async database session bound to the test app's engine."""
    async with app_instance.state.session_factory() as session:
        yield session


@pytest.fixture
async def seeded_db(app_instance, test_settings: Settings) -> AsyncIterator[None]:
    """Seed the 4 development demo accounts into the isolated test database."""
    async with app_instance.state.session_factory() as session:
        await seed_demo_users(session, test_settings)
    yield


@pytest.fixture
async def client(app_instance) -> AsyncIterator[AsyncClient]:
    """Yield an async HTTP client wired to the test FastAPI app."""
    async with AsyncClient(
        transport=ASGITransport(app=app_instance),
        base_url="http://localhost:3000",
    ) as async_client:
        yield async_client


async def login_client(
    client: AsyncClient,
    *,
    email: str,
    password: str = "TestDemoPassword!2026",
) -> str:
    """Perform CSRF bootstrap + login on an AsyncClient and return active CSRF token."""
    csrf_resp = await client.get("/api/v1/auth/csrf")
    assert csrf_resp.status_code == 200
    initial_csrf = csrf_resp.json()["csrf_token"]

    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
        headers={"X-CSRF-Token": initial_csrf},
    )
    assert resp.status_code == 200, resp.text
    rotated_csrf = client.cookies.get("nexus_csrf_token")
    assert rotated_csrf is not None
    assert rotated_csrf != initial_csrf
    return rotated_csrf
