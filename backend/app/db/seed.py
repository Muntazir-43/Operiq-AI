"""Idempotent development demo user seeder.

Run from backend directory:
    python -m app.db.seed
"""

import argparse
import asyncio
import logging
import sys
from dataclasses import dataclass
from getpass import getpass
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.core.security import hash_password, verify_password
from app.db.session import create_engine_and_sessionmaker
from app.models.enums import UserRole
from app.models.user import User

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DemoAccountSpec:
    email: str
    full_name: str
    role: UserRole

    @property
    def legacy_email(self) -> str:
        return f"{self.email.split('@', 1)[0]}@nexusai.dev"


DEMO_ACCOUNTS: tuple[DemoAccountSpec, ...] = (
    DemoAccountSpec(
        email="employee@operiq.example.com",
        full_name="Amina Employee",
        role=UserRole.EMPLOYEE,
    ),
    DemoAccountSpec(
        email="support@operiq.example.com",
        full_name="Bilal Support",
        role=UserRole.SUPPORT_AGENT,
    ),
    DemoAccountSpec(
        email="manager@operiq.example.com",
        full_name="Hina Manager",
        role=UserRole.MANAGER,
    ),
    DemoAccountSpec(
        email="admin@operiq.example.com",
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

    accounts = await _sample_accounts(session)
    if any(spec.legacy_email in accounts for spec in DEMO_ACCOUNTS):
        raise RuntimeError(
            "Legacy sample addresses exist. Preview the in-place update with "
            "python -m app.db.seed --upgrade-sample-accounts."
        )
    missing = [spec for spec in DEMO_ACCOUNTS if spec.email not in accounts]
    for spec in DEMO_ACCOUNTS:
        if (existing := accounts.get(spec.email)) is not None:
            _check_sample_identity(spec, existing)

    if missing:
        password = _sample_password(settings)
        for spec in missing:
            user = User(
                email=spec.email,
                full_name=spec.full_name,
                password_hash=hash_password(password),
                role=spec.role.value,
                is_active=True,
            )
            session.add(user)
            accounts[spec.email] = user

    await session.commit()
    return [accounts[spec.email] for spec in DEMO_ACCOUNTS]


def _sample_password(settings: Settings) -> str:
    password = settings.demo_seed_password.get_secret_value()
    if not 12 <= len(password) <= 128 or not password.strip() or password == "NexusDemo!2026":
        raise RuntimeError("Set a new local-only DEMO_SEED_PASSWORD (12-128 characters).")
    return password


async def _sample_accounts(session: AsyncSession) -> dict[str, User]:
    addresses = {address for spec in DEMO_ACCOUNTS for address in (spec.email, spec.legacy_email)}
    rows = (
        await session.scalars(
            select(User)
            .where(func.lower(User.email).in_(addresses))
            .execution_options(populate_existing=True)
        )
    ).all()
    accounts = {user.email.lower(): user for user in rows}
    if len(accounts) != len(rows):
        raise RuntimeError("Case-insensitive sample address collision. No accounts were changed.")
    return accounts


def _check_sample_identity(spec: DemoAccountSpec, user: User) -> None:
    if (user.full_name, user.role) != (spec.full_name, spec.role.value):
        raise RuntimeError(f"Sample address {user.email} is occupied by a different identity.")


async def plan_sample_account_upgrade(session: AsyncSession) -> list[tuple[DemoAccountSpec, User]]:
    """Find only unambiguous legacy sample rows, without writing anything."""
    accounts = await _sample_accounts(session)
    changes = []
    for spec in DEMO_ACCOUNTS:
        old = accounts.get(spec.legacy_email)
        current = accounts.get(spec.email)
        if old is not None:
            _check_sample_identity(spec, old)
            if current is not None:
                raise RuntimeError(f"Both sample addresses exist for {spec.role.value}.")
            changes.append((spec, old))
    return changes


async def upgrade_sample_accounts(
    session: AsyncSession, settings: Settings, old_password: str
) -> int:
    """Rename verified legacy samples and rotate their shared password in one transaction."""
    assert_seeding_allowed(settings)
    changes = await plan_sample_account_upgrade(session)
    if not changes:
        return 0
    password = _sample_password(settings)
    if password == old_password or not all(
        verify_password(old_password, user.password_hash) for _, user in changes
    ):
        raise RuntimeError("Use the existing sample password and a different new password.")

    try:
        for spec, user in changes:
            changed_id = await session.scalar(
                update(User)
                .where(
                    User.id == user.id,
                    User.email == user.email,
                    User.password_hash == user.password_hash,
                    User.full_name == spec.full_name,
                    User.role == spec.role.value,
                )
                .values(email=spec.email, password_hash=hash_password(password))
                .returning(User.id)
            )
            if changed_id is None:
                raise RuntimeError("A sample account changed during the update. Try a new preview.")
        await session.commit()
    except SQLAlchemyError:
        await session.rollback()
        raise RuntimeError(
            "SQLite rejected the sample account update. No changes were saved."
        ) from None
    except RuntimeError:
        await session.rollback()
        raise
    return len(changes)


async def _main(*, upgrade: bool, apply: bool) -> None:
    settings = get_settings()
    assert_seeding_allowed(settings)
    configure_logging(settings.log_level)
    if upgrade:
        database = make_url(settings.database_url)
        if (
            database.get_backend_name() != "sqlite"
            or not database.database
            or not Path(database.database).is_file()
        ):
            raise RuntimeError("The account upgrade requires an existing local SQLite file.")
        print(f"SQLite target: {Path(database.database).resolve()}")
    engine, session_factory = create_engine_and_sessionmaker(settings.database_url)
    try:
        async with session_factory() as session:
            if not upgrade:
                users = await seed_demo_users(session, settings)
                logger.info("Seeded/verified %d local sample accounts.", len(users))
                return
            changes = await plan_sample_account_upgrade(session)
            for spec, user in changes:
                print(f"{user.email} -> {spec.email}")
            if not changes:
                print("No legacy sample accounts found.")
                return
            if apply and not sys.stdin.isatty():
                raise RuntimeError("Apply must run in an interactive terminal.")
            confirmation = input("Type UPDATE SAMPLE ACCOUNTS to proceed: ") if apply else ""
            if confirmation == "UPDATE SAMPLE ACCOUNTS":
                count = await upgrade_sample_accounts(
                    session, settings, getpass("Existing sample password: ")
                )
                print(f"Updated {count} local sample accounts in place.")
            else:
                print("No changes made.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--upgrade-sample-accounts", action="store_true", help="Preview legacy renames"
    )
    parser.add_argument("--apply", action="store_true", help="Apply after interactive confirmation")
    args = parser.parse_args()
    if args.apply and not args.upgrade_sample_accounts:
        parser.error("--apply requires --upgrade-sample-accounts")
    try:
        asyncio.run(_main(upgrade=args.upgrade_sample_accounts, apply=args.apply))
    except RuntimeError as error:
        parser.exit(1, f"{error}\n")
