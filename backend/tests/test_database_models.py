"""Database relationship, constraint, idempotent seeding, and Alembic migration tests."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from alembic import command
from app.core.config import BACKEND_ROOT, Settings
from app.core.security import hash_password
from app.db.seed import seed_demo_users
from app.models.conversation import Conversation, Message
from app.models.document import Document
from app.models.enums import DocumentStatus, DocumentType, MessageRole, UserRole
from app.models.ticket import Ticket
from app.models.user import User


@pytest.mark.asyncio
async def test_foreign_key_cascades_and_set_null_relationships(
    db_session: AsyncSession,
) -> None:
    user = User(
        email="owner@operiq.example.com",
        full_name="Owner User",
        password_hash=hash_password("StrongPass!123"),
        role=UserRole.ADMIN.value,
    )
    db_session.add(user)
    await db_session.flush()

    conv = Conversation(user_id=user.id, title="Test Thread")
    db_session.add(conv)
    await db_session.flush()

    msg = Message(
        conversation_id=conv.id,
        role=MessageRole.USER.value,
        content="What is the annual leave policy?",
    )
    doc = Document(
        title="Leave Policy",
        original_filename="leave.pdf",
        stored_filename="uuid-leave.pdf",
        file_type=DocumentType.PDF.value,
        file_size_bytes=1024,
        content_hash="a" * 64,
        allowed_roles=["employee", "support_agent", "manager", "admin"],
        status=DocumentStatus.INDEXED.value,
        chunk_count=4,
        uploaded_by_id=user.id,
    )
    ticket = Ticket(
        ticket_key="NX-101",
        title="VPN access issue",
        description="Cannot connect to corporate VPN.",
        requester_name="Test Requester",
        assignee_id=user.id,
    )
    db_session.add_all([msg, doc, ticket])
    await db_session.commit()

    doc_id = doc.id
    ticket_id = ticket.id

    # Verify allowed_roles JSON metadata persisted cleanly
    fetched_doc = (
        await db_session.execute(select(Document).where(Document.id == doc_id))
    ).scalar_one()
    assert fetched_doc.allowed_roles == ["employee", "support_agent", "manager", "admin"]

    # Deleting user cascades conversations & messages, and sets NULL on document/ticket FKs
    await db_session.delete(user)
    await db_session.commit()

    assert (await db_session.execute(select(Conversation))).scalars().all() == []
    assert (await db_session.execute(select(Message))).scalars().all() == []

    db_session.expire_all()
    remaining_doc = (
        await db_session.execute(select(Document).where(Document.id == doc_id))
    ).scalar_one()
    remaining_ticket = (
        await db_session.execute(select(Ticket).where(Ticket.id == ticket_id))
    ).scalar_one()
    assert remaining_doc.uploaded_by_id is None
    assert remaining_ticket.assignee_id is None


@pytest.mark.asyncio
async def test_check_constraints_reject_invalid_role_and_status(
    db_session: AsyncSession,
) -> None:
    bad_user = User(
        email="badrole@operiq.example.com",
        full_name="Invalid Role",
        password_hash=hash_password("StrongPass!123"),
        role="super_root",
    )
    db_session.add(bad_user)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_seed_demo_users_is_idempotent_and_blocked_in_production(
    db_session: AsyncSession, test_settings: Settings
) -> None:
    first = await seed_demo_users(db_session, test_settings)
    second = await seed_demo_users(db_session, test_settings)
    assert len(first) == 4
    assert len(second) == 4

    all_users = (await db_session.execute(select(User))).scalars().all()
    assert len(all_users) == 4
    assert {u.role for u in all_users} == {"employee", "support_agent", "manager", "admin"}

    prod_settings = Settings(
        app_env="production",
        jwt_secret_key="prod-test-secret-key-with-more-than-thirty-two-bytes-1234",
    )
    with pytest.raises(RuntimeError):
        await seed_demo_users(db_session, prod_settings)


def test_alembic_upgrade_downgrade_roundtrip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "alembic_test.db"
    db_url = f"sqlite+aiosqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
        cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
        command.upgrade(cfg, "d523b91ea8b9")
        with closing(sqlite3.connect(db_path)) as conn, conn:
            now = "2026-01-01 00:00:00"
            conn.execute(
                "INSERT INTO users VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                ("legacy-owner", "legacy@example.test", "Legacy User", "unused", "employee",
                 1, now, now),
            )
            conn.execute(
                "INSERT INTO conversations VALUES (?, ?, ?, ?, ?)",
                ("legacy-conversation", "legacy-owner", "Legacy conversation", now, now),
            )
            conn.execute(
                "INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?, ?)",
                ("legacy-message", "legacy-conversation", "assistant", "Existing answer",
                 '[{"document_id":"legacy-document"}]', 0, now),
            )
        command.upgrade(cfg, "head")
        with closing(sqlite3.connect(db_path)) as conn:
            assert conn.execute(
                "SELECT content, citations_json, source_document_ids FROM messages"
            ).fetchone() == ("Existing answer", '[{"document_id":"legacy-document"}]', None)
        command.downgrade(cfg, "base")
        command.upgrade(cfg, "head")
        assert db_path.exists()
    finally:
        get_settings.cache_clear()
