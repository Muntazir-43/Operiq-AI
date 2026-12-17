"""Idempotent development demo user seeder.

Run from backend directory:
    python -m app.db.seed
"""

import asyncio
import logging
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.core.security import hash_password
from app.db.session import create_engine_and_sessionmaker
from app.models.enums import UserRole
from app.models.user import User

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DemoAccountSpec:
    email: str
    full_name: str
    role: UserRole


DEMO_ACCOUNTS: tuple[DemoAccountSpec, ...] = (
    DemoAccountSpec(
        email="employee@nexusai.dev",
        full_name="Amina Employee",
        role=UserRole.EMPLOYEE,
    ),
    DemoAccountSpec(
        email="support@nexusai.dev",
        full_name="Bilal Support",
        role=UserRole.SUPPORT_AGENT,
    ),
    DemoAccountSpec(
        email="manager@nexusai.dev",
        full_name="Hina Manager",
        role=UserRole.MANAGER,
    ),
    DemoAccountSpec(
        email="admin@nexusai.dev",
        full_name="Zain Administrator",
        role=UserRole.ADMIN,
    ),
)


ALLOWED_SEED_ENVS: frozenset[str] = frozenset({"development", "test"})


def assert_seeding_allowed(settings: Settings) -> None:
    """Fail closed unless APP_ENV is explicitly set to a non-production seedable environment."""
    env_value = getattr(settings, "app_env", None)
    if not isinstance(env_value, str) or env_value.strip().lower() not in ALLOWED_SEED_ENVS:
        raise RuntimeError(
            f"Refusing to run demo seeder in unsupported or ambiguous environment "
            f"(app_env={env_value!r}). Allowed environments: {sorted(ALLOWED_SEED_ENVS)}."
        )


async def seed_demo_users(session: AsyncSession, settings: Settings) -> list[User]:
    """Create missing development demo accounts idempotently.

    Fails closed unless running in an explicitly allowed non-production environment.
    """
    assert_seeding_allowed(settings)

    plain_password = settings.demo_seed_password.get_secret_value()
    password_hash = hash_password(plain_password)

    created_or_existing: list[User] = []
    for spec in DEMO_ACCOUNTS:
        result = await session.execute(select(User).where(User.email == spec.email))
        existing = result.scalar_one_or_none()
        if existing is not None:
            created_or_existing.append(existing)
            continue

        user = User(
            email=spec.email,
            full_name=spec.full_name,
            password_hash=password_hash,
            role=spec.role.value,
            is_active=True,
        )
        session.add(user)
        created_or_existing.append(user)

    await session.commit()
    return created_or_existing


async def _main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    engine, session_factory = create_engine_and_sessionmaker(settings.database_url)
    try:
        async with session_factory() as session:
            users = await seed_demo_users(session, settings)
            logger.info("Seeded/verified %d development demo accounts.", len(users))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_main())
