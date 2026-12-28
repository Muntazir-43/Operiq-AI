"""Integration tests for persistent multi-turn RAG conversations, citations, and failure safety."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import REPO_ROOT, Settings
from app.core.errors import ExternalServiceError
from app.db.seed_sample_docs import seed_sample_documents
from tests.conftest import login_client
from tests.fakes import DeterministicFakeLLM, DeterministicTestEmbedder

SAMPLE_DIR = REPO_ROOT / "data" / "sample_docs"


class FailingFakeLLM:
    """Fake LLM that simulates an upstream provider outage."""

    @property
    def model_name(self) -> str:
        return "failing-fake-llm"

    async def generate(self, *, system_prompt: str, user_prompt: str) -> str:
        raise ExternalServiceError("Simulated upstream LLM timeout.")


@pytest.mark.asyncio
async def test_start_conversation_and_multiturn_followup_persist_citations(
    app_instance,
    test_settings: Settings,
    seeded_db: None,
) -> None:
    embedder = DeterministicTestEmbedder()
    fake_llm = DeterministicFakeLLM()
    app_instance.state.embedder = embedder
    app_instance.state.llm_provider = fake_llm
    app_instance.state.settings.rag_relevance_threshold = 0.2

    async with app_instance.state.session_factory() as session:
        await seed_sample_documents(
            session=session,
            settings=test_settings,
            embedder=embedder,
            vector_store=app_instance.state.vector_store,
            sample_dir=SAMPLE_DIR,
        )

    async with AsyncClient(
        transport=ASGITransport(app=app_instance), base_url="http://localhost:3000"
    ) as ac:
        csrf = await login_client(ac, email="employee@operiq.example.com")

        # Turn 1: atomic start creates conversation + 2 messages with citations
        turn1 = await ac.post(
            "/api/v1/conversations/start",
            json={"content": "How many casual leave days are employees entitled to?"},
            headers={"X-CSRF-Token": csrf},
        )
        assert turn1.status_code == 201, turn1.text
        t1 = turn1.json()
        conv_id = t1["conversation"]["id"]
        assert "casual leave" in t1["conversation"]["title"].lower()
        assert t1["user_message"]["role"] == "user"
        assert t1["assistant_message"]["role"] == "assistant"
        assert t1["assistant_message"]["abstained"] is False
        assert len(t1["assistant_message"]["citations_json"]) >= 1
        assert "Leave Policy" in t1["assistant_message"]["citations_json"][0]["document_title"]

        # Turn 2: follow-up passes prior conversation history into LLM prompt and persists
        turn2 = await ac.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "What is the maximum business meal reimbursement per day?"},
            headers={"X-CSRF-Token": csrf},
        )
        assert turn2.status_code == 201, turn2.text
        assert len(fake_llm.calls) == 2
        assert "<conversation_history>" in fake_llm.calls[1][1]
        assert "casual leave" in fake_llm.calls[1][1].lower()

        # Reload conversation from DB -> all 4 persisted messages in chronological order
        detail = await ac.get(f"/api/v1/conversations/{conv_id}")
        assert detail.status_code == 200
        msgs = detail.json()["messages"]
        assert len(msgs) == 4
        assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]
        assert msgs[1]["citations_json"] is not None
        assert msgs[3]["citations_json"] is not None


@pytest.mark.asyncio
async def test_failed_llm_leaves_no_empty_conversation_or_orphaned_user_message(
    app_instance,
    test_settings: Settings,
    seeded_db: None,
) -> None:
    embedder = DeterministicTestEmbedder()
    app_instance.state.embedder = embedder
    app_instance.state.settings.rag_relevance_threshold = 0.2

    async with app_instance.state.session_factory() as session:
        await seed_sample_documents(
            session=session,
            settings=test_settings,
            embedder=embedder,
            vector_store=app_instance.state.vector_store,
            sample_dir=SAMPLE_DIR,
        )

    async with AsyncClient(
        transport=ASGITransport(app=app_instance), base_url="http://localhost:3000"
    ) as ac:
        csrf = await login_client(ac, email="employee@operiq.example.com")

        # 1. Failing /start must NOT create an empty conversation in SQLite
        app_instance.state.llm_provider = FailingFakeLLM()
        failed_start = await ac.post(
            "/api/v1/conversations/start",
            json={"content": "How many annual leave days do employees get?"},
            headers={"X-CSRF-Token": csrf},
        )
        assert failed_start.status_code == 502
        listed = await ac.get("/api/v1/conversations")
        assert listed.json()["total"] == 0

        # 2. Recover LLM, create valid turn 1
        app_instance.state.llm_provider = DeterministicFakeLLM()
        ok_start = await ac.post(
            "/api/v1/conversations/start",
            json={"content": "How many annual leave days do employees get?"},
            headers={"X-CSRF-Token": csrf},
        )
        assert ok_start.status_code == 201
        conv_id = ok_start.json()["conversation"]["id"]

        # 3. Failing follow-up must NOT leave an orphaned user message in the thread
        app_instance.state.llm_provider = FailingFakeLLM()
        failed_followup = await ac.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "What is the business meal reimbursement limit?"},
            headers={"X-CSRF-Token": csrf},
        )
        assert failed_followup.status_code == 502

        detail = await ac.get(f"/api/v1/conversations/{conv_id}")
        assert detail.status_code == 200
        assert len(detail.json()["messages"]) == 2


@pytest.mark.asyncio
async def test_abstention_persists_cleanly_and_cross_user_message_post_blocked(
    app_instance,
    test_settings: Settings,
    seeded_db: None,
) -> None:
    embedder = DeterministicTestEmbedder()
    app_instance.state.embedder = embedder
    app_instance.state.llm_provider = DeterministicFakeLLM()
    app_instance.state.settings.rag_relevance_threshold = 0.25

    async with app_instance.state.session_factory() as session:
        await seed_sample_documents(
            session=session,
            settings=test_settings,
            embedder=embedder,
            vector_store=app_instance.state.vector_store,
            sample_dir=SAMPLE_DIR,
        )

    async with (
        AsyncClient(
            transport=ASGITransport(app=app_instance), base_url="http://localhost:3000"
        ) as emp_ac,
        AsyncClient(
            transport=ASGITransport(app=app_instance), base_url="http://localhost:3000"
        ) as admin_ac,
    ):
        emp_csrf = await login_client(emp_ac, email="employee@operiq.example.com")
        admin_csrf = await login_client(admin_ac, email="admin@operiq.example.com")

        # Unrelated question abstains cleanly with null citations
        abstain_resp = await emp_ac.post(
            "/api/v1/conversations/start",
            json={"content": "Quantum supernovas orbiting Neptune telescopes"},
            headers={"X-CSRF-Token": emp_csrf},
        )
        assert abstain_resp.status_code == 201
        abstain_data = abstain_resp.json()
        conv_id = abstain_data["conversation"]["id"]
        assert abstain_data["assistant_message"]["abstained"] is True
        assert abstain_data["assistant_message"]["citations_json"] is None

        # CSRF missing on follow-up -> 403
        no_csrf = await emp_ac.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "Follow-up without CSRF"},
        )
        assert no_csrf.status_code == 403

        # Admin cannot post messages into employee's conversation -> 404
        cross_user = await admin_ac.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"content": "Trying to inject into another user's thread"},
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert cross_user.status_code == 404
