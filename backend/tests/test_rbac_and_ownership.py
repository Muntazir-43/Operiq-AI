"""Role-by-role backend RBAC and cross-user resource ownership isolation tests."""

import pytest
from httpx import ASGITransport, AsyncClient

from tests.conftest import login_client


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("email", "expected_docs", "expected_tickets", "expected_overview"),
    [
        ("employee@operiq.example.com", 403, 403, 403),
        ("support@operiq.example.com", 403, 200, 403),
        ("manager@operiq.example.com", 403, 200, 200),
        ("admin@operiq.example.com", 200, 200, 200),
    ],
)
async def test_role_based_access_matrix_enforced_on_backend(
    app_instance,
    seeded_db: None,
    email: str,
    expected_docs: int,
    expected_tickets: int,
    expected_overview: int,
) -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app_instance),
        base_url="http://localhost:3000",
    ) as ac:
        await login_client(ac, email=email)

        conv_resp = await ac.get("/api/v1/conversations")
        assert conv_resp.status_code == 200

        docs_resp = await ac.get("/api/v1/documents")
        assert docs_resp.status_code == expected_docs

        tickets_resp = await ac.get("/api/v1/tickets")
        assert tickets_resp.status_code == expected_tickets

        overview_resp = await ac.get("/api/v1/overview/metrics")
        assert overview_resp.status_code == expected_overview


@pytest.mark.asyncio
async def test_unauthenticated_direct_api_requests_rejected(client: AsyncClient) -> None:
    for path in [
        "/api/v1/auth/me",
        "/api/v1/conversations",
        "/api/v1/documents",
        "/api/v1/tickets",
        "/api/v1/overview/metrics",
    ]:
        resp = await client.get(path)
        assert resp.status_code == 401


@pytest.mark.asyncio
async def test_cross_user_conversation_isolation_even_for_admin(
    app_instance, seeded_db: None
) -> None:
    async with (
        AsyncClient(
            transport=ASGITransport(app=app_instance),
            base_url="http://localhost:3000",
        ) as employee_client,
        AsyncClient(
            transport=ASGITransport(app=app_instance),
            base_url="http://localhost:3000",
        ) as admin_client,
    ):
        emp_csrf = await login_client(employee_client, email="employee@operiq.example.com")
        admin_csrf = await login_client(admin_client, email="admin@operiq.example.com")

        created = await employee_client.post(
            "/api/v1/conversations",
            json={"title": "Private HR Leave Question"},
            headers={"X-CSRF-Token": emp_csrf},
        )
        assert created.status_code == 201
        conv_id = created.json()["id"]

        # Owner can read their own conversation
        owner_read = await employee_client.get(f"/api/v1/conversations/{conv_id}")
        assert owner_read.status_code == 200
        assert owner_read.json()["title"] == "Private HR Leave Question"

        # Another user (even admin) cannot list, read, or delete owner's conversation
        admin_list = await admin_client.get("/api/v1/conversations")
        assert admin_list.status_code == 200
        assert admin_list.json()["total"] == 0

        admin_read = await admin_client.get(f"/api/v1/conversations/{conv_id}")
        assert admin_read.status_code == 404

        admin_delete = await admin_client.delete(
            f"/api/v1/conversations/{conv_id}",
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert admin_delete.status_code == 404

        # Owner can delete their own conversation
        owner_delete = await employee_client.delete(
            f"/api/v1/conversations/{conv_id}",
            headers={"X-CSRF-Token": emp_csrf},
        )
        assert owner_delete.status_code == 204
        assert (await employee_client.get(f"/api/v1/conversations/{conv_id}")).status_code == 404
