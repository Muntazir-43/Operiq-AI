"""Authentication and role-module mapping service."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AuthenticationError, AuthorizationError
from app.core.security import verify_dummy_password, verify_password
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.auth import UserRead

ROLE_ALLOWED_MODULES: dict[UserRole, list[str]] = {
    UserRole.EMPLOYEE: ["assistant", "settings"],
    UserRole.SUPPORT_AGENT: ["assistant", "tickets", "settings"],
    UserRole.MANAGER: ["assistant", "tickets", "overview", "settings"],
    UserRole.ADMIN: ["assistant", "knowledge-base", "tickets", "overview", "settings"],
}


def get_allowed_modules(role: str) -> list[str]:
    """Return the permitted application modules for a role."""
    try:
        enum_role = UserRole(role)
    except ValueError:
        return []
    return list(ROLE_ALLOWED_MODULES[enum_role])


def build_user_read(user: User) -> UserRead:
    """Serialize a User ORM instance into a safe UserRead DTO without sensitive fields."""
    return UserRead(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=UserRole(user.role),
        is_active=user.is_active,
        allowed_modules=get_allowed_modules(user.role),
        created_at=user.created_at,
    )


async def authenticate_user(db: AsyncSession, email: str, password: str) -> User:
    """Verify user credentials via Argon2id and reject inactive accounts."""
    normalized_email = email.strip().lower()
    result = await db.execute(select(User).where(User.email == normalized_email))
    user = result.scalar_one_or_none()

    if user is None:
        verify_dummy_password(password)
        raise AuthenticationError("Invalid email or password")

    if not verify_password(password, user.password_hash):
        raise AuthenticationError("Invalid email or password")

    if not user.is_active:
        raise AuthorizationError("This account is inactive")

    return user
