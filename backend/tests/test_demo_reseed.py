"""Regression coverage for synthetic-only corpus replacement."""

from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.context import DemoScope
from app.core.config import Settings
from app.core.errors import ConflictError
from app.db.sample_policy_assets import SAMPLE_DOCS_DIR, ensure_binary_sample_docs
from app.db.seed_sample_docs import (
    SAMPLE_DOC_SPECS,
    isolated_demo_settings,
    seed_sample_documents,
)
from app.models import Document
from app.rag.retriever import RAGRetriever
from app.rag.text_processor import compute_sha256
from app.rag.vector_store import ChromaVectorStore
from tests.fakes import DeterministicTestEmbedder


def test_binary_fixtures_reproduce_shipped_hashes_and_never_overwrite(tmp_path: Path) -> None:
    ensure_binary_sample_docs(tmp_path)
    for name in ("02_leave_policy.pdf", "03_reimbursement_policy.docx"):
        assert (tmp_path / name).read_bytes() == (SAMPLE_DOCS_DIR / name).read_bytes()
    sentinel = tmp_path / "02_leave_policy.pdf"
    sentinel.write_bytes(b"existing file")
    ensure_binary_sample_docs(tmp_path)
    assert sentinel.read_bytes() == b"existing file"


def test_isolated_workspace_refuses_existing_data(tmp_path: Path, test_settings: Settings) -> None:
    existing = tmp_path / "prior"
    existing.mkdir()
    original = existing / "demo.db"
    original.write_bytes(b"original data")
    with pytest.raises(FileExistsError):
        isolated_demo_settings(test_settings, existing)
    assert original.read_bytes() == b"original data"
    isolated = isolated_demo_settings(test_settings, tmp_path / "new")
    assert isolated.database_url.endswith("/new/demo.db")
    assert isolated.chroma_dir_path.parent == tmp_path / "new"
    assert isolated.upload_dir_path.parent == tmp_path / "new"
    assert isolated.database_url != test_settings.database_url


async def test_reseed_is_idempotent_and_matches_agent_provenance(
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    store = ChromaVectorStore(test_settings.chroma_dir_path)
    embedder = DeterministicTestEmbedder()
    for _ in range(2):
        result = await seed_sample_documents(
            session=db_session, settings=test_settings, embedder=embedder, vector_store=store
        )
        assert len(result) == len(SAMPLE_DOC_SPECS)
    rows = {row.id: row for row in (await db_session.scalars(select(Document))).all()}
    assert len(rows) == len(SAMPLE_DOC_SPECS)
    scope = DemoScope.load()
    hashes = {row.content_hash for row in rows.values()}
    assert hashes <= scope.documents.keys()
    legacy = set(scope.documents) - hashes
    assert len(legacy) == 1
    assert set(scope.documents[legacy.pop()].allowed_roles) == {"admin", "manager"}
    from app.models.enums import UserRole

    retriever = RAGRetriever(embedder=embedder, vector_store=store, relevance_threshold=0)
    candidates = await retriever.retrieve(
        query="How long does temporary elevated access last?",
        user_role=UserRole.EMPLOYEE,
    )
    assert candidates
    assert all(rows[chunk.document_id].content_hash == chunk.content_hash for chunk in candidates)
    assert any("Temporary elevated access expires" in chunk.raw_excerpt for chunk in candidates)


async def test_in_place_seed_refuses_mixed_corpus(
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    old = b"Older policy preserved for an existing workspace"
    db_session.add(
        Document(
            title="Older policy",
            original_filename="01_employee_handbook.txt",
            stored_filename="old.txt",
            file_type="txt",
            file_size_bytes=len(old),
            content_hash=compute_sha256(old),
            allowed_roles=["admin"],
            status="indexed",
            chunk_count=1,
        )
    )
    await db_session.commit()
    store = ChromaVectorStore(test_settings.chroma_dir_path)
    with pytest.raises(ConflictError, match="earlier or different demo corpus"):
        await seed_sample_documents(
            session=db_session,
            settings=test_settings,
            embedder=DeterministicTestEmbedder(),
            vector_store=store,
        )
    assert await db_session.scalar(select(func.count()).select_from(Document)) == 1
    assert await db_session.scalar(select(Document.content_hash)) == compute_sha256(old)
