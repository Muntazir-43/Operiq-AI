"""Password hashing (Argon2id), JWT session tokens, and double-submit CSRF utilities."""

import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Response
from jwt import InvalidTokenError
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from app.core.config import Settings

_password_hasher = PasswordHash((Argon2Hasher(),))
# Pre-computed Argon2id hash used when an account does not exist to equalize verification timing.
_DUMMY_PASSWORD_HASH = _password_hasher.hash("operiq-dummy-timing-equalizer-password")


@dataclass(frozen=True, slots=True)
class TokenPayload:
    """Validated JWT claims extracted from an access token."""

    user_id: str
    role: str
    jti: str


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2id hash."""
    try:
        return _password_hasher.verify(plain_password, password_hash)
    except Exception:
        return False


def verify_dummy_password(plain_password: str) -> None:
    """Run constant-work Argon2id verification for unknown emails."""
    try:
        _password_hasher.verify(plain_password, _DUMMY_PASSWORD_HASH)
    except Exception:
        return


def create_access_token(
    *,
    user_id: str,
    role: str,
    settings: Settings,
    expires_delta: timedelta | None = None,
) -> str:
    """Issue a signed JWT with exp, iat, iss, aud, sub, role, and jti claims."""
    now = datetime.now(UTC)
    expire = now + (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.jwt_access_token_expire_minutes)
    )
    payload = {
        "sub": user_id,
        "role": role,
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(
        payload,
        settings.jwt_secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(token: str, settings: Settings) -> TokenPayload | None:
    """Decode and validate JWT signature, algorithm allow-list, exp, iss, and aud."""
    try:
        raw = jwt.decode(
            token,
            settings.jwt_secret_key.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            options={"require": ["sub", "role", "exp", "iss", "aud", "jti"]},
        )
    except InvalidTokenError:
        return None

    user_id = raw.get("sub")
    role = raw.get("role")
    jti = raw.get("jti")
    if not isinstance(user_id, str) or not isinstance(role, str) or not isinstance(jti, str):
        return None
    return TokenPayload(user_id=user_id, role=role, jti=jti)


def generate_csrf_token() -> str:
    """Generate a cryptographically secure random CSRF token."""
    return secrets.token_urlsafe(32)


def verify_csrf_tokens(cookie_token: str | None, header_token: str | None) -> bool:
    """Validate double-submit CSRF tokens using constant-time comparison."""
    if not cookie_token or not header_token:
        return False
    return hmac.compare_digest(cookie_token, header_token)


def is_secure_cookie_mode(settings: Settings) -> bool:
    """Always enforce Secure cookies in production or when explicitly enabled."""
    return settings.cookie_secure or settings.app_env == "production"


def set_auth_cookies(
    response: Response,
    *,
    access_token: str,
    csrf_token: str,
    settings: Settings,
) -> None:
    """Set HttpOnly JWT session cookie and readable double-submit CSRF cookie."""
    secure = is_secure_cookie_mode(settings)
    max_age = settings.jwt_access_token_expire_minutes * 60

    response.set_cookie(
        key=settings.cookie_name,
        value=access_token,
        max_age=max_age,
        httponly=True,
        secure=secure,
        samesite=settings.cookie_samesite,
        path="/",
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        max_age=max_age,
        httponly=False,
        secure=secure,
        samesite=settings.cookie_samesite,
        path="/",
    )


def set_csrf_cookie(response: Response, *, csrf_token: str, settings: Settings) -> None:
    """Issue a CSRF token cookie without altering session auth cookies."""
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        max_age=settings.jwt_access_token_expire_minutes * 60,
        httponly=False,
        secure=is_secure_cookie_mode(settings),
        samesite=settings.cookie_samesite,
        path="/",
    )


def clear_auth_cookies(response: Response, *, settings: Settings) -> None:
    """Clear both session and CSRF cookies on logout."""
    secure = is_secure_cookie_mode(settings)
    response.delete_cookie(
        key=settings.cookie_name,
        httponly=True,
        secure=secure,
        samesite=settings.cookie_samesite,
        path="/",
    )
    response.delete_cookie(
        key=settings.csrf_cookie_name,
        httponly=False,
        secure=secure,
        samesite=settings.cookie_samesite,
        path="/",
    )
