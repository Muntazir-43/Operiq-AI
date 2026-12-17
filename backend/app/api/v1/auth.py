"""Authentication endpoints: CSRF bootstrap, rate-limited login, logout, and session hydration."""

from fastapi import APIRouter, Request, Response, status

from app.api.deps import CsrfProtected, CurrentUser, DbSession, SettingsDep
from app.core.errors import AuthenticationError, AuthorizationError, RateLimitError
from app.core.rate_limit import LoginRateLimiter
from app.core.security import (
    clear_auth_cookies,
    create_access_token,
    generate_csrf_token,
    set_auth_cookies,
    set_csrf_cookie,
)
from app.schemas.auth import (
    AuthSessionResponse,
    CsrfTokenResponse,
    LoginRequest,
    LogoutResponse,
)
from app.services.auth_service import authenticate_user, build_user_read

router = APIRouter(prefix="/auth", tags=["auth"])


def _client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


@router.get(
    "/csrf",
    response_model=CsrfTokenResponse,
    summary="Issue a fresh double-submit CSRF token cookie",
)
async def issue_csrf_token(
    response: Response,
    settings: SettingsDep,
) -> CsrfTokenResponse:
    """Issue a cryptographically secure host-only CSRF token cookie."""
    token = generate_csrf_token()
    set_csrf_cookie(response, csrf_token=token, settings=settings)
    return CsrfTokenResponse(csrf_token=token)


@router.post(
    "/login",
    response_model=AuthSessionResponse,
    dependencies=[CsrfProtected],
    summary="Authenticate user with rate limiting and HttpOnly JWT + rotated CSRF cookies",
)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: DbSession,
    settings: SettingsDep,
) -> AuthSessionResponse:
    """Verify credentials with Argon2id, enforce rate limiting, and rotate CSRF token."""
    limiter: LoginRateLimiter = request.app.state.login_rate_limiter
    ip = _client_ip(request)
    email = str(payload.email).strip().lower()

    decision = limiter.check(ip=ip, email=email)
    if not decision.allowed:
        raise RateLimitError(
            "Too many failed login attempts. Please wait before trying again.",
            retry_after_seconds=decision.retry_after_seconds,
        )

    try:
        user = await authenticate_user(db, email, payload.password)
    except (AuthenticationError, AuthorizationError):
        post_decision = limiter.record_failure(ip=ip, email=email)
        if not post_decision.allowed:
            raise RateLimitError(
                "Too many failed login attempts. Please wait before trying again.",
                retry_after_seconds=post_decision.retry_after_seconds,
            ) from None
        raise

    limiter.record_success(ip=ip, email=email)
    access_token = create_access_token(
        user_id=user.id,
        role=user.role,
        settings=settings,
    )
    rotated_csrf = generate_csrf_token()
    set_auth_cookies(
        response,
        access_token=access_token,
        csrf_token=rotated_csrf,
        settings=settings,
    )
    return AuthSessionResponse(user=build_user_read(user))


@router.post(
    "/logout",
    response_model=LogoutResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[CsrfProtected],
    summary="Clear authenticated session and CSRF cookies",
)
async def logout(
    _current_user: CurrentUser,
    response: Response,
    settings: SettingsDep,
) -> LogoutResponse:
    """Terminate the current browser session by clearing auth and CSRF cookies."""
    clear_auth_cookies(response, settings=settings)
    return LogoutResponse(status="logged_out")


@router.get(
    "/me",
    response_model=AuthSessionResponse,
    summary="Hydrate authenticated user session and role permissions",
)
async def get_me(current_user: CurrentUser) -> AuthSessionResponse:
    """Return the currently authenticated active user without sensitive fields."""
    return AuthSessionResponse(user=build_user_read(current_user))
