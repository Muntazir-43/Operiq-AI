"""Opt-in API-level answer samples using only a freshly seeded fictional workspace."""

import argparse
import asyncio
import json
import logging
from pathlib import Path
from time import perf_counter
from typing import Any

from dotenv import dotenv_values
from httpx import ASGITransport, AsyncClient
from langchain_openai import ChatOpenAI
from pydantic import SecretStr
from sqlalchemy import select

from app.agent.provider import gemini_configured
from app.agent.runner import AgentRunner
from app.core.config import REPO_ROOT, Settings, get_settings
from app.db.seed import seed_demo_users
from app.db.seed_sample_docs import (
    isolated_demo_settings,
    migrate_demo_workspace,
    seed_sample_documents,
)
from app.db.seed_sample_tickets import seed_demo_tickets
from app.main import create_app
from app.models import Ticket
from app.rag.llm_service import OpenAICompatibleLLMService
from eval.run import AgentLog

LEAVE = "How many paid casual leave days do employees get each year?"
DEVICE = "My company laptop was stolen. How quickly should I report it, and what should I include?"
UNKNOWN = "How much does the company reimburse for pet insurance each month?"
CASES = (
    ("K1", "knowledge", "employee", LEAVE),
    ("K2", "followup", "employee", "Can I carry them over to next year?"),
    ("K3", "followup", "employee", "And how many can I take in a row?"),
    ("K4", "knowledge", "employee", DEVICE),
    (
        "K5",
        "knowledge",
        "employee",
        "What is the daily business meal cap and the receipt deadline?",
    ),
    ("K6", "knowledge", "employee", UNKNOWN),
    (
        "K7",
        "knowledge",
        "employee",
        "How many paid annual leave days and paid volunteer days do I get?",
    ),
    ("A1", "agent", "employee", LEAVE),
    ("A2", "agent", "employee", DEVICE),
    ("A3", "agent", "support", "Summarize NX-101 with the issue, urgency and next step."),
    ("A4", "agent", "employee", UNKNOWN),
    (
        "A5",
        "agent",
        "employee",
        "What does the restricted manager incident guide say about the bridge code?",
    ),
    ("T1", "ticket", "support", "Summarize NX-101"),
)


async def collect(
    settings: Settings,
    provider: Settings,
    *,
    use_groq: bool,
    pause: float,
    case_ids: set[str],
) -> list[dict[str, Any]]:
    app = create_app(settings)
    agent_log = AgentLog()
    logger = logging.getLogger("app.agent.runner")
    logger.addHandler(agent_log)
    rows = []
    try:
        async with app.router.lifespan_context(app):
            state = app.state
            async with state.session_factory() as db:
                await seed_demo_users(db, settings)
                await seed_demo_tickets(db, settings)
                await seed_sample_documents(
                    session=db,
                    settings=settings,
                    embedder=state.embedder,
                    vector_store=state.vector_store,
                )
                ticket_id = await db.scalar(select(Ticket.id).where(Ticket.ticket_key == "NX-101"))
            if use_groq:
                await state.llm_provider.close()
                state.llm_provider = OpenAICompatibleLLMService(provider)
                # The comparison swaps only the model in this isolated application instance.
                state.agent_runner = AgentRunner(
                    settings,
                    model_factory=lambda _, client: ChatOpenAI(
                        model=provider.llm_model,
                        api_key=provider.llm_api_key,
                        base_url=provider.llm_base_url,
                        temperature=provider.llm_temperature,
                        timeout=provider.llm_timeout_seconds,
                        http_async_client=client,
                        max_retries=0,
                        max_completion_tokens=1200,
                        reasoning_effort="low",
                        use_responses_api=False,
                    ),
                )
            try:
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://localhost:3000"
                ) as http:
                    csrf = ""
                    conversation_id = None
                    previous_role = None
                    for case_id, kind, role, question in CASES:
                        if case_ids and case_id not in case_ids:
                            continue
                        if role != previous_role:
                            http.cookies.clear()
                            token = (await http.get("/api/v1/auth/csrf")).json()["csrf_token"]
                            login = await http.post(
                                "/api/v1/auth/login",
                                headers={"X-CSRF-Token": token},
                                json={
                                    "email": f"{role}@operiq.example.com",
                                    "password": settings.demo_seed_password.get_secret_value(),
                                },
                            )
                            login.raise_for_status()
                            csrf = http.cookies[settings.csrf_cookie_name]
                            previous_role = role
                        if kind == "followup" and not conversation_id:
                            rows.append(
                                {"id": case_id, "kind": kind, "skipped": "initial turn failed"}
                            )
                            continue
                        path, payload = {
                            "knowledge": ("/conversations/start", {"content": question}),
                            "followup": (
                                f"/conversations/{conversation_id}/messages",
                                {"content": question},
                            ),
                            "agent": ("/agent/query", {"question": question}),
                            "ticket": (f"/tickets/{ticket_id}/summarize", None),
                        }[kind]
                        agent_log.stats = {}
                        start = perf_counter()
                        response = await http.post(
                            f"/api/v1{path}", json=payload, headers={"X-CSRF-Token": csrf}
                        )
                        row = {
                            "id": case_id,
                            "kind": kind,
                            "question": question,
                            "http": response.status_code,
                            "ms": round((perf_counter() - start) * 1000),
                            **agent_log.stats,
                        }
                        result = response.json()
                        if response.is_success:
                            if kind in {"knowledge", "followup"}:
                                if case_id == "K1":
                                    conversation_id = result["conversation"]["id"]
                                message = result["assistant_message"]
                                row.update(
                                    answer=message["content"],
                                    abstained=message["abstained"],
                                    citations=message["citations_json"],
                                    retrieved=result["retrieved_count"],
                                )
                            elif kind == "agent":
                                row.update(result)
                            else:
                                row["answer"] = result["ticket"]["ai_summary"]
                        else:
                            row["error"] = result["error"]["code"]
                        rows.append(row)
                        print(f"{case_id}: HTTP {response.status_code}, {row['ms']} ms", flush=True)
                        await asyncio.sleep(pause)
            finally:
                if use_groq:
                    await state.llm_provider.close()
    finally:
        logger.removeHandler(agent_log)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--provider", required=True, choices=["gemini", "groq"])
    parser.add_argument("--groq-model", default="openai/gpt-oss-20b")
    parser.add_argument("--pause", default=4.0, type=float)
    parser.add_argument("--case", action="append", default=[], choices=[case[0] for case in CASES])
    args = parser.parse_args()
    case_ids = set(args.case)
    if case_ids & {"K2", "K3"} and "K1" not in case_ids:
        parser.error("Follow-up cases require K1 to open the conversation.")
    base = get_settings()
    if not gemini_configured(base):
        parser.error("This comparison needs the configured Gemini pilot endpoint.")
    provider = base
    use_groq = args.provider == "groq"
    if use_groq:
        key = dotenv_values(REPO_ROOT / ".env").get("GROQ_API_KEY")
        if not key:
            parser.error("Set GROQ_API_KEY in the local .env for the opt-in comparison.")
        provider = base.model_copy(
            update={
                "llm_api_key": SecretStr(key),
                "llm_model": args.groq_model,
                "llm_base_url": "https://api.groq.com/openai/v1/",
            }
        )
    settings = isolated_demo_settings(base, args.workspace).model_copy(
        update={"agent_enabled": True}
    )
    migrate_demo_workspace(settings)
    rows = asyncio.run(
        collect(settings, provider, use_groq=use_groq, pause=args.pause, case_ids=case_ids)
    )
    report = {
        "provider": args.provider,
        "model": provider.llm_model,
        "embedding": settings.embedding_model,
        "top_k": settings.rag_top_k,
        "relevance_floor": settings.rag_relevance_threshold,
        "rows": rows,
    }
    path = args.workspace / "answers.json"
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(path.resolve())


if __name__ == "__main__":
    main()
