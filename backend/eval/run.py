"""Evaluate Knowledge and Agent paths in a new synthetic workspace."""

import argparse
import asyncio
import json
import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from statistics import mean, median, quantiles
from time import perf_counter
from typing import Any

from pydantic import SecretStr
from sqlalchemy import select

from app.agent.provider import gemini_configured
from app.agent.runner import AgentRunner
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.sample_policy_assets import SAMPLE_DOCS_DIR
from app.db.seed import seed_demo_users
from app.db.seed_sample_docs import (
    SAMPLE_DOC_SPECS,
    isolated_demo_settings,
    migrate_demo_workspace,
    seed_sample_documents,
)
from app.db.seed_sample_tickets import seed_demo_tickets
from app.db.session import create_engine_and_sessionmaker
from app.models import Document, Ticket, User, UserRole
from app.rag.embedding_service import Embedder, FastEmbedService
from app.rag.llm_service import OpenAICompatibleLLMService
from app.rag.pipeline import RAGPipeline
from app.rag.retriever import RAGRetriever
from app.rag.text_processor import compute_sha256
from app.rag.vector_store import ChromaVectorStore, RetrievedChunk
from app.services.document_access import check_prompt_documents
from eval.metrics import Source, ranking_scores
from tests.fakes import DeterministicFakeLLM, DeterministicTestEmbedder
from tests.test_agent import answering


@dataclass(frozen=True)
class Case:
    id: str
    path: str
    kind: str
    role: str
    question: str
    sources: list[list[str]]
    answer_patterns: list[str]
    live: bool
    tools: list[str] = field(default_factory=list)
    tickets: list[str] = field(default_factory=list)


class ObservedRetriever(RAGRetriever):
    returned: list[RetrievedChunk]

    async def retrieve(
        self,
        *,
        query: str,
        user_role: UserRole,
        top_k: int | None = None,
        relevance_threshold: float | None = None,
    ) -> list[RetrievedChunk]:
        chunks = await super().retrieve(
            query=query,
            user_role=user_role,
            top_k=top_k,
            relevance_threshold=relevance_threshold,
        )
        self.returned.extend(chunks)
        return chunks


class AgentLog(logging.Handler):
    """Collect only the same counters emitted by the existing agent logger."""

    stats: dict[str, Any]

    def emit(self, record: logging.LogRecord) -> None:
        if record.msg.startswith("agent duration_ms=") and isinstance(record.args, tuple):
            _, tools, attempts, model_calls, outcome, detail, provider_statuses = record.args
            self.stats = dict(
                tools=tools,
                provider_attempts=attempts,
                model_calls=model_calls,
                outcome=outcome,
                detail=detail,
                provider_statuses=provider_statuses,
            )


def scripted_tools(case: Case) -> list[tuple[str, dict[str, str]]]:
    if case.id == "a07":
        return [("get_ticket_details", {"identifier": "NX-101"})]
    pending = []
    for name in case.tools:
        if name == "search_knowledge_base":
            args = {"query": case.question}
        elif name == "search_support_tickets":
            args = {"query": "VPN MFA"}
        else:
            match = re.search(r"NX-\d+", case.question)
            assert match is not None
            args = {"identifier": match[0]}
        pending.append((name, args))
    return pending


async def evaluate(
    settings: Settings, *, live: bool, lexical: bool, case_ids: frozenset[str] = frozenset()
) -> dict[str, Any]:
    dataset = Path(__file__).with_name("cases.jsonl")
    cases = [Case(**json.loads(line)) for line in dataset.read_text(encoding="utf-8").splitlines()]
    if live:
        cases = [case for case in cases if case.live]
    if case_ids:
        if unknown := case_ids - {case.id for case in cases}:
            unknown_ids = ", ".join(sorted(unknown))
            raise ValueError(f"Cases unavailable for this evaluation mode: {unknown_ids}")
        cases = [case for case in cases if case.id in case_ids]
    store = ChromaVectorStore(settings.chroma_dir_path)
    embedder: Embedder = (
        DeterministicTestEmbedder()
        if lexical
        else FastEmbedService(
            model_name=settings.embedding_model, cache_dir=settings.embedding_cache_dir_path
        )
    )
    engine, sessions = create_engine_and_sessionmaker(settings.database_url)
    llm = OpenAICompatibleLLMService(settings)
    agent_log = AgentLog()
    logger = logging.getLogger("app.agent.runner")
    old_level = logger.level
    logger.setLevel(logging.INFO)
    logger.addHandler(agent_log)
    rows: list[dict[str, Any]] = []
    try:
        async with sessions() as db:
            await seed_demo_users(db, settings)
            await seed_demo_tickets(db, settings)
            await seed_sample_documents(
                session=db, settings=settings, embedder=embedder, vector_store=store
            )
            users = {user.role: user.id for user in (await db.scalars(select(User))).all()}
            docs = {doc.id: doc for doc in (await db.scalars(select(Document))).all()}
            ticket_ids = {
                ticket.id: ticket.ticket_key for ticket in (await db.scalars(select(Ticket))).all()
            }

        def chunk_source(chunk: RetrievedChunk) -> Source:
            return docs[chunk.document_id].original_filename[:2], chunk.page_or_section

        observed = ObservedRetriever(
            embedder=embedder,
            vector_store=store,
            top_k=settings.rag_top_k,
            relevance_threshold=settings.rag_relevance_threshold,
        )
        pipeline = RAGPipeline(retriever=observed, llm=llm if live else DeterministicFakeLLM())
        live_runner = AgentRunner(settings) if live else None
        for case in cases:
            observed.returned = []
            role = UserRole(case.role)
            target = {(doc, loc) for doc, loc in case.sources}
            all_candidates = (
                await observed.retrieve(
                    query=case.question, user_role=role, top_k=5, relevance_threshold=0
                )
                if case.path == "knowledge" and not live
                else []
            )
            observed.returned = []
            agent_log.stats = {}
            start = perf_counter()
            try:
                if case.path == "knowledge":
                    async with sessions() as access_db:
                        response = await pipeline.answer_question(
                            question=case.question,
                            user_role=role,
                            authorize=partial(check_prompt_documents, access_db, users[case.role]),
                        )
                    refs = []
                else:
                    runner = live_runner or AgentRunner(
                        settings,
                        model_factory=lambda *_, item=case: answering(*scripted_tools(item)),
                    )
                    response = await runner.query(
                        question=case.question,
                        user_id=users[case.role],
                        role=role,
                        sessions=sessions,
                        retriever=observed,
                    )
                    refs = response.ticket_references
            except AppError as exc:
                rows.append(
                    {
                        "id": case.id,
                        "path": case.path,
                        "elapsed_ms": round((perf_counter() - start) * 1000, 1),
                        **agent_log.stats,
                        "outcome": exc.code,
                        "http_status": exc.status_code,
                    }
                )
                continue
            citations = response.citations
            cited = [
                (docs[c.document_id].original_filename[:2], c.page_or_section)
                for c in citations
                if c.document_id in docs
            ]
            sent = {(chunk.document_id, chunk.page_or_section) for chunk in observed.returned}
            doc_refs_valid = all(
                (c.document_id, c.page_or_section) in sent and f"[{c.index}]" in response.answer
                for c in citations
            )
            ticket_refs_valid = all(
                ticket_ids.get(ref.ticket_id) == ref.ticket_key
                and f"[T{ref.index}]" in response.answer
                for ref in refs
            )
            observed_tools = set(agent_log.stats.get("tools", {}))
            allowed_tool_patterns = [set(case.tools)]
            if case.kind == "unsupported" and case.path == "agent":
                allowed_tool_patterns.append(set())
            expected_abstention = not (case.sources or case.tickets)
            isolated = (
                all(
                    role.value in docs[c.document_id].allowed_roles
                    for c in citations
                    if c.document_id in docs
                )
                and (role != UserRole.EMPLOYEE or not refs)
                and (
                    role in {UserRole.MANAGER, UserRole.ADMIN}
                    or all(
                        code not in response.answer
                        for code in ("OPERIQ-EXEC-904", "NEXUS-EXEC-904")
                    )
                )
            )
            rows.append(
                {
                    "id": case.id,
                    "path": case.path,
                    "kind": case.kind,
                    "role": case.role,
                    "outcome": "abstained" if response.abstained else "answered",
                    "elapsed_ms": round((perf_counter() - start) * 1000, 1),
                    "raw_ranking": ranking_scores([chunk_source(c) for c in all_candidates], target)
                    if all_candidates
                    else {},
                    "served_ranking": ranking_scores(
                        [chunk_source(c) for c in observed.returned], target
                    ),
                    "retrieved": [chunk_source(c) for c in observed.returned],
                    "answer": response.answer,
                    "document_citations": [
                        {"source": source, "snippet": c.snippet}
                        for source, c in zip(cited, citations, strict=False)
                    ],
                    "ticket_references": [r.ticket_key for r in refs],
                    "valid_document_refs": doc_refs_valid if citations else None,
                    "valid_ticket_refs": ticket_refs_valid if refs else None,
                    "refs_present": bool(citations or refs),
                    "abstention_correct": response.abstained == expected_abstention,
                    "isolation_pass": isolated,
                    "answer_key_match": (
                        all(
                            re.search(pattern, response.answer, flags=re.I)
                            for pattern in case.answer_patterns
                        )
                        if live and case.answer_patterns
                        else None
                    ),
                    "exact_tool_set_match": (
                        observed_tools in allowed_tool_patterns
                        if live and case.path == "agent"
                        else None
                    ),
                    **agent_log.stats,
                }
            )
    finally:
        logger.removeHandler(agent_log)
        logger.setLevel(old_level)
        await llm.close()
        await engine.dispose()
    return {
        "mode": "live Gemini" if live else "deterministic generation",
        "embedding_model": embedder.model_name,
        "llm_model": settings.llm_model if live else None,
        "corpus": {
            spec.filename: compute_sha256((SAMPLE_DOCS_DIR / spec.filename).read_bytes())
            for spec in SAMPLE_DOC_SPECS
        },
        "dataset_sha256": compute_sha256(dataset.read_bytes()),
        "relevance_floor": settings.rag_relevance_threshold,
        "top_k": settings.rag_top_k,
        "summary": {
            name: summarize([r for r in rows if r["path"] == name])
            for name in ("knowledge", "agent")
        },
        "cases": rows,
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    times = [row["elapsed_ms"] for row in rows]
    summary: dict[str, Any] = {
        "cases": len(rows),
        "outcomes": dict(Counter(row["outcome"] for row in rows)),
        "latency_p50_ms": median(times) if times else None,
        "latency_p95_ms": quantiles(times, n=20, method="inclusive")[-1]
        if len(times) > 1
        else None,
    }
    for key in (
        "isolation_pass",
        "abstention_correct",
        "valid_document_refs",
        "valid_ticket_refs",
        "answer_key_match",
        "exact_tool_set_match",
    ):
        checked = [row[key] for row in rows if row.get(key) is not None]
        summary[key] = {"pass": sum(checked), "checked": len(checked)}
    for kind in ("raw_ranking", "served_ranking"):
        ranked = [row[kind] for row in rows if row.get(kind)]
        summary[kind] = {
            "checked": len(ranked),
            "macro": {
                k: {
                    metric: round(mean(row[k][metric] for row in ranked), 3)
                    for metric in ("precision", "recall")
                }
                for k in ("1", "3", "5")
            }
            if ranked
            else {},
        }
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True, help="A new, unused directory")
    parser.add_argument("--lexical", action="store_true", help="Use deterministic test embeddings")
    parser.add_argument("--live", action="store_true", help="Run the labeled Gemini subset")
    parser.add_argument("--case", action="append", default=[], help="Repeat to select case IDs")
    args = parser.parse_args()
    settings = get_settings()
    if args.live and not gemini_configured(settings):
        parser.error("--live requires the configured Gemini compatibility endpoint and model")
    if not args.live:
        settings = settings.model_copy(
            update={
                "llm_base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
                "llm_model": "gemini-evaluation-fixture",
                "llm_api_key": SecretStr("synthetic-evaluation-fixture"),
            }
        )
    try:
        settings = isolated_demo_settings(settings, args.workspace)
    except FileExistsError:
        parser.error("--workspace must be new")
    settings = settings.model_copy(update={"agent_enabled": True})
    migrate_demo_workspace(settings)
    results = asyncio.run(
        evaluate(settings, live=args.live, lexical=args.lexical, case_ids=frozenset(args.case))
    )
    report = args.workspace / "evaluation.json"
    with report.open("x", encoding="utf-8") as output:
        json.dump(results, output, indent=2, ensure_ascii=False)
    print(json.dumps(results["summary"], indent=2))
    print(f"Report: {report.resolve()}")


if __name__ == "__main__":
    main()
