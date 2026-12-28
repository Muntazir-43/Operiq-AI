"""Regression tests for revocation, authoritative retrieval, and contested writes."""

import asyncio
from threading import Barrier, Event

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.errors import ConflictError
from app.models import Document, Message, Ticket, User
from app.models.enums import DocumentType
from app.schemas.ticket import TicketUpdate
from app.services import document_service, ticket_service
from app.services.conversation_service import HIDDEN_MESSAGE
from tests.conftest import login_client
from tests.fakes import DeterministicFakeLLM, DeterministicTestEmbedder


@pytest.mark.asyncio
@pytest.mark.parametrize("revocation", ["role", "acl", "deleted", "legacy", "in_flight"])
async def test_saved_knowledge_rechecks_provenance(
    app_instance, client: AsyncClient, seeded_db: None, revocation: str
) -> None:
    state = app_instance.state
    state.embedder = DeterministicTestEmbedder()
    state.settings.rag_relevance_threshold = 0
    state.llm_provider = DeterministicFakeLLM("SYNTHETIC_ASSISTANT_ONLY [1]")
    async with state.session_factory() as db:
        for title, roles, text in (
            ("Travel", ["admin", "manager", "employee"], "travel expenses hotel meals policy"),
            ("Budget", ["admin", "manager"], "restricted budget SYNTHETIC_PRIVATE_EVIDENCE"),
        ):
            doc = await document_service.ingest_document_bytes(
                db=db,
                settings=state.settings,
                embedder=state.embedder,
                vector_store=state.vector_store,
                uploaded_by=None,
                original_filename=f"{title}.txt",
                file_bytes=text.encode(),
                doc_type=DocumentType.TXT,
                title=title,
                allowed_roles=roles,
            )
            if title == "Budget":
                restricted_id = doc.id

    csrf = await login_client(client, email="manager@operiq.example.com")
    headers = {"X-CSRF-Token": csrf}
    turn = await client.post(
        "/api/v1/conversations/start",
        json={"content": "travel expenses hotel meals policy"},
        headers=headers,
    )
    assert turn.status_code == 201, turn.text
    assistant = turn.json()["assistant_message"]
    assert assistant["citations_json"][0]["document_title"] == "Travel"
    conversation_url = f"/api/v1/conversations/{turn.json()['conversation']['id']}"
    assert "SYNTHETIC_PRIVATE_EVIDENCE" in state.llm_provider.calls[0][1]
    if revocation not in {"in_flight", "legacy"}:
        state.settings.rag_top_k = 1
        follow_up = await client.post(
            f"{conversation_url}/messages",
            json={"content": "travel expenses hotel meals policy"},
            headers=headers,
        )
        assert follow_up.status_code == 201, follow_up.text
        prompt = state.llm_provider.calls[-1][1]
        assert "SYNTHETIC_ASSISTANT_ONLY" in prompt  # Only the saved history reused this evidence.
        assert "SYNTHETIC_PRIVATE_EVIDENCE" not in prompt
        async with state.session_factory() as db:
            stored = await db.get(Message, follow_up.json()["assistant_message"]["id"])
            assert stored is not None and restricted_id in stored.source_document_ids

    async def revoke() -> None:
        async with state.session_factory() as db:
            stored = await db.get(Message, assistant["id"])
            assert stored is not None and restricted_id in stored.source_document_ids
            restricted = await db.get(Document, restricted_id)
            assert restricted is not None
            if revocation == "legacy":
                stored.source_document_ids = None
                db.add(Message(
                    conversation_id=stored.conversation_id,
                    role="user",
                    content="SYNTHETIC_LEGACY_QUOTE",
                ))
            elif revocation == "role":
                user = await db.scalar(
                    select(User).where(User.email == "manager@operiq.example.com")
                )
                assert user is not None
                user.role = "employee"
            elif revocation == "deleted":
                # Deliberately leave the Chroma vectors behind to exercise stale index entries.
                await db.delete(restricted)
            else:
                restricted.allowed_roles = ["admin"]
            await db.commit()

    if revocation == "in_flight":
        class RevokingLLM(DeterministicFakeLLM):
            async def generate(self, *, system_prompt: str, user_prompt: str) -> str:
                assert "SYNTHETIC_PRIVATE_EVIDENCE" in user_prompt
                await revoke()
                return "SYNTHETIC_ASSISTANT_ONLY [1]"

        state.llm_provider = RevokingLLM()
        response = await client.post(
            f"{conversation_url}/messages",
            json={"content": "travel expenses hotel meals policy"},
            headers=headers,
        )
        assert response.status_code == 201, response.text
        assert response.json()["assistant_message"]["abstained"]
        assert "SYNTHETIC_ASSISTANT_ONLY" not in response.text
    else:
        await revoke()

    detail = await client.get(conversation_url)
    assert detail.status_code == 200
    hidden = detail.json()["messages"][1]
    assert hidden["content"] == HIDDEN_MESSAGE
    assert hidden["citations_json"] is None
    if revocation not in {"in_flight", "legacy"}:
        assert [message["content"] for message in detail.json()["messages"][2:]] == [
            HIDDEN_MESSAGE, HIDDEN_MESSAGE,
        ]
    if revocation == "legacy":
        assert detail.json()["messages"][2]["content"] == HIDDEN_MESSAGE
    assert "SYNTHETIC_ASSISTANT_ONLY" not in detail.text
    async with state.session_factory() as db:
        stored = await db.get(Message, assistant["id"])
        assert stored is not None and "SYNTHETIC_ASSISTANT_ONLY" in stored.content

    fake = DeterministicFakeLLM()
    state.llm_provider = fake
    response = await client.post(
        f"{conversation_url}/messages",
        json={"content": "travel expenses hotel meals policy"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    assert fake.calls
    prompt = fake.calls[-1][1]
    assert "SYNTHETIC_ASSISTANT_ONLY" not in prompt
    assert "SYNTHETIC_LEGACY_QUOTE" not in prompt
    if revocation != "legacy":
        assert "SYNTHETIC_PRIVATE_EVIDENCE" not in prompt


@pytest.mark.asyncio
async def test_duplicate_upload_and_delete_during_indexing(app_instance, monkeypatch) -> None:
    state = app_instance.state
    extracts = Barrier(2, timeout=10)
    embedding_started, release_embedding = Event(), Event()
    extract = document_service.extract_sections
    embedder = DeterministicTestEmbedder()
    embed = embedder.embed_texts

    def synchronized_extract(*args):
        extracts.wait()
        return extract(*args)

    def waiting_embed(texts):
        embedding_started.set()
        assert release_embedding.wait(timeout=10)
        return embed(texts)

    monkeypatch.setattr(document_service, "extract_sections", synchronized_extract)
    monkeypatch.setattr(embedder, "embed_texts", waiting_embed)

    async def upload():
        async with state.session_factory() as db:
            return await document_service.ingest_document_bytes(
                db=db,
                settings=state.settings,
                embedder=embedder,
                vector_store=state.vector_store,
                uploaded_by=None,
                original_filename="race.txt",
                file_bytes=b"Fictional policy for concurrent ingestion.",
                doc_type=DocumentType.TXT,
                title=None,
                allowed_roles=["admin"],
            )

    uploads = [asyncio.create_task(upload()) for _ in range(2)]
    try:
        assert await asyncio.to_thread(embedding_started.wait, 10)
        async with state.session_factory() as db:
            document_id = await db.scalar(select(Document.id))
            assert document_id
            with pytest.raises(ConflictError):
                await document_service.delete_document_safely(
                    db=db,
                    settings=state.settings,
                    vector_store=state.vector_store,
                    document_id=document_id,
                )
    finally:
        release_embedding.set()
        results = await asyncio.gather(*uploads, return_exceptions=True)
    assert sum(isinstance(result, ConflictError) for result in results) == 1
    winner = next(result for result in results if isinstance(result, Document))
    assert winner.status == "indexed"
    assert list(state.settings.upload_dir_path.iterdir()) == [
        state.settings.upload_dir_path / winner.stored_filename
    ]
    async with state.session_factory() as db:
        await document_service.delete_document_safely(
            db=db,
            settings=state.settings,
            vector_store=state.vector_store,
            document_id=winner.id,
        )
    assert state.vector_store.count_by_document_id(winner.id) == 0
    assert list(state.settings.upload_dir_path.iterdir()) == []


@pytest.mark.asyncio
async def test_ticket_claim_and_summary_reject_stale_snapshots(
    app_instance, seeded_db: None, monkeypatch
) -> None:
    sessions = app_instance.state.session_factory
    async with sessions() as db:
        support = await db.scalar(select(User).where(User.email == "support@operiq.example.com"))
        assert support is not None
        second = User(
            email="support2@example.test", full_name="Support Two",
            role="support_agent", password_hash=support.password_hash,
        )
        ticket = Ticket(
            ticket_key="NX-999", title="Synthetic ticket", description="Initial description",
            requester_name="Demo User", ai_summary="Snapshot from before the assignment",
        )
        db.add_all([second, ticket])
        await db.commit()
        ticket_id = ticket.id
        staff = [support.id, second.id]

    barrier = asyncio.Barrier(2)
    validate_assignee = ticket_service._validate_assignee

    async def synchronized_validation(*args, **kwargs):
        await validate_assignee(*args, **kwargs)
        await asyncio.wait_for(barrier.wait(), 10)

    monkeypatch.setattr(ticket_service, "_validate_assignee", synchronized_validation)

    async def claim(staff_id):
        async with sessions() as db:
            actor = await db.get(User, staff_id)
            assert actor is not None
            return await ticket_service.update_ticket(
                db, actor=actor, ticket_id=ticket_id, payload=TicketUpdate(assignee_id=staff_id)
            )

    claims = await asyncio.gather(*(claim(staff_id) for staff_id in staff), return_exceptions=True)
    assert sum(isinstance(result, ConflictError) for result in claims) == 1
    winner = next(result for result in claims if not isinstance(result, BaseException))
    assert winner.assignee_id in staff
    assert winner.ai_summary is None

    class EditingLLM(DeterministicFakeLLM):
        async def generate(self, *, system_prompt: str, user_prompt: str) -> str:
            assert "Initial description" in user_prompt
            async with sessions() as writer:
                actor = await writer.get(User, staff[0])
                assert actor is not None
                await ticket_service.update_ticket(
                    writer, actor=actor, ticket_id=ticket_id,
                    payload=TicketUpdate(description="Revised synthetic description"),
                )
            return "Summary of initial description"

    async with sessions() as db:
        with pytest.raises(ConflictError):
            await ticket_service.summarize_ticket(db, ticket_id=ticket_id, llm=EditingLLM())
        current = await db.get(Ticket, ticket_id)
        assert current is not None and current.description == "Revised synthetic description"
        assert current.assignee_id == winner.assignee_id
        assert current.ai_summary is None
