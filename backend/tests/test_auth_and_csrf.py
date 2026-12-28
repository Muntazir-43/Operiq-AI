"""Integration tests for Argon2id auth, JWT cookies, CSRF protection, and inactive users."""

from datetime import timedelta

import jwt
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import create_access_token, is_secure_cookie_mode
from app.models.user import User
from tests.conftest import login_client


@pytest.mark.asyncio
async def test_login_success_sets_httponly_cookie_and_hides_password_hash(
    client: AsyncClient, seeded_db: None
) -> None:
    csrf_resp = await client.get("/api/v1/auth/csrf")
    csrf = csrf_resp.json()["csrf_token"]

    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@operiq.example.com", "password": "TestDemoPassword!2026"},
        headers={"X-CSRF-Token": csrf},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["user"]["email"] == "admin@operiq.example.com"
    assert data["user"]["role"] == "admin"
    assert "password_hash" not in resp.text
    assert "knowledge-base" in data["user"]["allowed_modules"]

    set_cookie_headers = resp.headers.get_list("set-cookie")
    auth_cookie_header = next(h for h in set_cookie_headers if "nexus_access_token=" in h)
    csrf_cookie_header = next(h for h in set_cookie_headers if "nexus_csrf_token=" in h)
    assert "HttpOnly" in auth_cookie_header
    assert "samesite=lax" in auth_cookie_header.lower()
    assert "domain=" not in auth_cookie_header.lower()
    assert "domain=" not in csrf_cookie_header.lower()
    assert "path=/" in csrf_cookie_header.lower()
    assert "max-age=" in csrf_cookie_header.lower()


@pytest.mark.asyncio
async def test_login_rejects_wrong_password_and_unknown_email(
    client: AsyncClient, seeded_db: None
) -> None:
    csrf = (await client.get("/api/v1/auth/csrf")).json()["csrf_token"]

    wrong_pw = await client.post(
        "/api/v1/auth/login",
        json={"email": "employee@operiq.example.com", "password": "WrongPassword!"},
        headers={"X-CSRF-Token": csrf},
    )
    assert wrong_pw.status_code == 401

    unknown = await client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@operiq.example.com", "password": "TestDemoPassword!2026"},
        headers={"X-CSRF-Token": csrf},
    )
    assert unknown.status_code == 401


@pytest.mark.asyncio
async def test_auth_me_and_logout_lifecycle(client: AsyncClient, seeded_db: None) -> None:
    unauth = await client.get("/api/v1/auth/me")
    assert unauth.status_code == 401

    csrf = await login_client(client, email="employee@operiq.example.com")

    me_resp = await client.get("/api/v1/auth/me")
    assert me_resp.status_code == 200
    assert me_resp.json()["user"]["email"] == "employee@operiq.example.com"
    assert me_resp.json()["user"]["role"] == "employee"
    assert me_resp.json()["user"]["allowed_modules"] == ["assistant", "settings"]

    # Logout without CSRF fails closed
    bad_logout = await client.post("/api/v1/auth/logout")
    assert bad_logout.status_code == 403

    # Logout with valid CSRF succeeds and invalidates cookie session
    ok_logout = await client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    assert ok_logout.status_code == 200
    assert ok_logout.json()["status"] == "logged_out"

    after_logout = await client.get("/api/v1/auth/me")
    assert after_logout.status_code == 401


@pytest.mark.asyncio
async def test_invalid_expired_and_wrong_claim_jwt_tokens_rejected(
    app_instance, test_settings: Settings, db_session: AsyncSession, seeded_db: None
) -> None:
    user = (
        await db_session.execute(select(User).where(User.email == "employee@operiq.example.com"))
    ).scalar_one()

    expired_token = create_access_token(
        user_id=user.id,
        role=user.role,
        settings=test_settings,
        expires_delta=timedelta(seconds=-10),
    )
    wrong_aud_token = jwt.encode(
        {
            "sub": user.id,
            "role": user.role,
            "iss": test_settings.jwt_issuer,
            "aud": "wrong-audience",
            "exp": 4_102_444_800,
            "jti": "test-jti",
        },
        test_settings.jwt_secret_key.get_secret_value(),
        algorithm="HS256",
    )
    wrong_iss_token = jwt.encode(
        {
            "sub": user.id,
            "role": user.role,
            "iss": "evil-issuer",
            "aud": test_settings.jwt_audience,
            "exp": 4_102_444_800,
            "jti": "test-jti",
        },
        test_settings.jwt_secret_key.get_secret_value(),
        algorithm="HS256",
    )

    for bad_token in ["not-a-jwt", expired_token, wrong_aud_token, wrong_iss_token]:
        async with AsyncClient(
            transport=ASGITransport(app=app_instance),
            base_url="http://localhost:3000",
            cookies={test_settings.cookie_name: bad_token},
        ) as ac:
            resp = await ac.get("/api/v1/auth/me")
            assert resp.status_code == 401


@pytest.mark.asyncio
async def test_inactive_user_cannot_authenticate_or_reuse_session(
    client: AsyncClient, db_session: AsyncSession, seeded_db: None
) -> None:
    # Login while active
    await login_client(client, email="employee@operiq.example.com")
    assert (await client.get("/api/v1/auth/me")).status_code == 200

    # Deactivate user in DB
    user = (
        await db_session.execute(select(User).where(User.email == "employee@operiq.example.com"))
    ).scalar_one()
    user.is_active = False
    await db_session.commit()

    # Existing valid JWT session is immediately rejected
    me_after = await client.get("/api/v1/auth/me")
    assert me_after.status_code == 403

    # Fresh login attempt is also rejected
    csrf = (await client.get("/api/v1/auth/csrf")).json()["csrf_token"]
    login_after = await client.post(
        "/api/v1/auth/login",
        json={"email": "employee@operiq.example.com", "password": "TestDemoPassword!2026"},
        headers={"X-CSRF-Token": csrf},
    )
    assert login_after.status_code == 403


@pytest.mark.asyncio
async def test_csrf_rejection_on_missing_mismatch_and_bad_origin(
    client: AsyncClient, seeded_db: None
) -> None:
    # Login without CSRF cookie/header -> 403
    no_csrf_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@operiq.example.com", "password": "TestDemoPassword!2026"},
    )
    assert no_csrf_login.status_code == 403

    # Login with mismatched CSRF -> 403
    await client.get("/api/v1/auth/csrf")
    mismatch_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@operiq.example.com", "password": "TestDemoPassword!2026"},
        headers={"X-CSRF-Token": "wrong-token"},
    )
    assert mismatch_login.status_code == 403

    # Authenticated state-changing route without CSRF or from evil origin -> 403
    valid_csrf = await login_client(client, email="admin@operiq.example.com")

    no_hdr = await client.post("/api/v1/conversations", json={"title": "Blocked"})
    assert no_hdr.status_code == 403

    evil_origin = await client.post(
        "/api/v1/conversations",
        json={"title": "Cross-site"},
        headers={"X-CSRF-Token": valid_csrf, "Origin": "https://evil.example.com"},
    )
    assert evil_origin.status_code == 403

    allowed_req = await client.post(
        "/api/v1/conversations",
        json={"title": "Allowed"},
        headers={"X-CSRF-Token": valid_csrf, "Origin": "http://localhost:3000"},
    )
    assert allowed_req.status_code == 201


def test_production_mode_enforces_secure_cookies() -> None:
    prod_settings = Settings(
        app_env="production",
        cookie_secure=False,
        jwt_secret_key="prod-test-secret-key-with-more-than-thirty-two-bytes-1234",
    )
    assert is_secure_cookie_mode(prod_settings) is True


@pytest.mark.asyncio
async def test_login_rate_limiting_enforces_cooldown_with_retry_after(
    app_instance, seeded_db: None
) -> None:
    app_instance.state.login_rate_limiter.reset()
    async with AsyncClient(
        transport=ASGITransport(app=app_instance),
        base_url="http://localhost:3000",
    ) as ac:
        csrf = (await ac.get("/api/v1/auth/csrf")).json()["csrf_token"]
        for _ in range(4):
            r = await ac.post(
                "/api/v1/auth/login",
                json={"email": "employee@operiq.example.com", "password": "WrongPassword!"},
                headers={"X-CSRF-Token": csrf},
            )
            assert r.status_code == 401

        # 5th failed attempt triggers cooldown (429 + Retry-After)
        fifth = await ac.post(
            "/api/v1/auth/login",
            json={"email": "employee@operiq.example.com", "password": "WrongPassword!"},
            headers={"X-CSRF-Token": csrf},
        )
        assert fifth.status_code == 429
        assert "retry-after" in fifth.headers
        assert int(fifth.headers["retry-after"]) > 0

        # Subsequent attempt with valid password is still blocked during cooldown
        blocked = await ac.post(
            "/api/v1/auth/login",
            json={"email": "employee@operiq.example.com", "password": "TestDemoPassword!2026"},
            headers={"X-CSRF-Token": csrf},
        )
        assert blocked.status_code == 429
