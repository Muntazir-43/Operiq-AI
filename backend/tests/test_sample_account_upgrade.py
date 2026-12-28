"""Check that explicit sample renames preserve ownership and reject unsafe updates."""

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import hash_password, verify_password
from app.db.seed import (
    DEMO_ACCOUNTS,
    plan_sample_account_upgrade,
    seed_demo_users,
    upgrade_sample_accounts,
)
from app.models import Conversation, Ticket, User
from tests.conftest import login_client

OLD_FIXTURE_PASSWORD = "LegacyFixtureOnly!2025"


async def test_verified_rename_keeps_existing_session_and_relationships(
    db_session: AsyncSession, client: AsyncClient, test_settings: Settings
) -> None:
    spec = DEMO_ACCOUNTS[1]
    user = User(
        email=spec.legacy_email,
        full_name=spec.full_name,
        role=spec.role.value,
        password_hash=hash_password(OLD_FIXTURE_PASSWORD),
    )
    db_session.add(user)
    await db_session.flush()
    user_id = user.id
    conversation = Conversation(user_id=user_id, title="Existing sample conversation")
    ticket = Ticket(
        ticket_key="NX-999",
        title="Assigned test ticket",
        description="Fictional issue",
        requester_name="Sample Requester",
        assignee_id=user_id,
    )
    db_session.add_all([conversation, ticket])
    await db_session.commit()

    await login_client(client, email=spec.legacy_email, password=OLD_FIXTURE_PASSWORD)
    assert [item.id for _, item in await plan_sample_account_upgrade(db_session)] == [user_id]
    assert user.email == spec.legacy_email
    with pytest.raises(RuntimeError, match="Legacy sample addresses exist"):
        await seed_demo_users(db_session, test_settings)
    with pytest.raises(RuntimeError, match="existing sample password"):
        await upgrade_sample_accounts(db_session, test_settings, "Incorrect fixture password")
    assert user.email == spec.legacy_email

    assert await upgrade_sample_accounts(db_session, test_settings, OLD_FIXTURE_PASSWORD) == 1
    await db_session.refresh(user)
    assert user.id == user_id
    assert user.email == spec.email
    assert conversation.user_id == user_id
    assert ticket.assignee_id == user_id
    assert not verify_password(OLD_FIXTURE_PASSWORD, user.password_hash)
    who = await client.get("/api/v1/auth/me")
    assert who.status_code == 200
    assert who.json()["user"]["email"] == spec.email
    await login_client(
        client, email=spec.email, password=test_settings.demo_seed_password.get_secret_value()
    )
    assert await upgrade_sample_accounts(db_session, test_settings, OLD_FIXTURE_PASSWORD) == 0


async def test_collision_aborts_all_renames_and_seeding_requires_password(
    db_session: AsyncSession, test_settings: Settings
) -> None:
    empty_settings = Settings(_env_file=None, demo_seed_password="")
    with pytest.raises(RuntimeError, match="DEMO_SEED_PASSWORD"):
        await seed_demo_users(db_session, empty_settings)

    first, second = DEMO_ACCOUNTS[:2]
    old_hash = hash_password(OLD_FIXTURE_PASSWORD)
    db_session.add_all(
        [
            User(
                email=spec.legacy_email,
                full_name=spec.full_name,
                role=spec.role.value,
                password_hash=old_hash,
            )
            for spec in (first, second)
        ]
    )
    db_session.add(
        User(
            email=second.email,
            full_name="Different account",
            role="employee",
            password_hash=old_hash,
        )
    )
    await db_session.commit()

    with pytest.raises(RuntimeError, match="Both sample addresses exist"):
        await upgrade_sample_accounts(db_session, test_settings, OLD_FIXTURE_PASSWORD)
    accounts = {user.email: user for user in (await db_session.scalars(select(User))).all()}
    assert set(accounts) == {first.legacy_email, second.legacy_email, second.email}
    assert all(account.password_hash == old_hash for account in accounts.values())
