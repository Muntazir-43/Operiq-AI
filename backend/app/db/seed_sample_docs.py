"""Synthetic demonstration company policy generator and idempotent RAG seeder.

Run from backend directory:
    python -m app.db.seed_sample_docs
"""

import argparse
import asyncio
import logging
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import BACKEND_ROOT, Settings, get_settings
from app.core.errors import ConflictError
from app.core.logging import configure_logging
from app.db.sample_policy_assets import SAMPLE_DOCS_DIR, ensure_binary_sample_docs
from app.db.seed import assert_seeding_allowed, seed_demo_users
from app.db.seed_sample_tickets import seed_demo_tickets
from app.db.session import create_engine_and_sessionmaker
from app.models.document import Document
from app.models.enums import DocumentStatus, UserRole
from app.models.user import User
from app.rag.embedding_service import Embedder, FastEmbedService
from app.rag.text_processor import compute_sha256
from app.rag.vector_store import ChromaVectorStore, VectorStore
from app.services.document_service import ingest_local_file

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class SampleDocSpec:
    filename: str
    title: str
    allowed_roles: list[str]


SAMPLE_DOC_SPECS: tuple[SampleDocSpec, ...] = (
    SampleDocSpec(
        filename="01_employee_handbook.txt",
        title="Employee Handbook (Synthetic Demo)",
        allowed_roles=[r.value for r in UserRole],
    ),
    SampleDocSpec(
        filename="02_leave_policy.pdf",
        title="Annual & Casual Leave Policy (Synthetic Demo)",
        allowed_roles=[r.value for r in UserRole],
    ),
    SampleDocSpec(
        filename="03_reimbursement_policy.docx",
        title="Expense Reimbursement Policy (Synthetic Demo)",
        allowed_roles=[r.value for r in UserRole],
    ),
    SampleDocSpec(
        filename="04_onboarding_policy.txt",
        title="New Hire Onboarding Guide (Synthetic Demo)",
        allowed_roles=[r.value for r in UserRole],
    ),
    SampleDocSpec(
        filename="05_manager_restricted_policy.txt",
        title="Manager Compensation & Escalation Policy (Restricted Demo)",
        allowed_roles=[UserRole.MANAGER.value, UserRole.ADMIN.value],
    ),
    SampleDocSpec(
        filename="06_support_operations_playbook.txt",
        title="Support Operations & SLA Playbook (Synthetic Demo)",
        allowed_roles=[UserRole.SUPPORT_AGENT.value, UserRole.MANAGER.value, UserRole.ADMIN.value],
    ),
    SampleDocSpec(
        filename="07_security_access_guide.txt",
        title="Security & Access Guide (Synthetic Demo)",
        allowed_roles=[r.value for r in UserRole],
    ),
)


async def seed_sample_documents(
    *,
    session: AsyncSession,
    settings: Settings,
    embedder: Embedder,
    vector_store: VectorStore,
    sample_dir: Path = SAMPLE_DOCS_DIR,
) -> list[str]:
    """Ingest all synthetic sample policy docs idempotently (skips duplicates by SHA-256)."""
    assert_seeding_allowed(settings)
    ensure_binary_sample_docs(sample_dir)
    corpus_hashes = {}
    for spec in SAMPLE_DOC_SPECS:
        path = sample_dir / spec.filename
        corpus_hashes[spec.filename] = compute_sha256(path.read_bytes())
    current_rows = (
        await session.scalars(select(Document).where(Document.original_filename.in_(corpus_hashes)))
    ).all()
    if any(row.content_hash != corpus_hashes[row.original_filename] for row in current_rows):
        raise ConflictError(
            "This workspace contains an earlier or different demo corpus. "
            "Use --fresh-workspace with a new directory to keep all existing data."
        )
    admin_user = (
        await session.execute(select(User).where(User.role == UserRole.ADMIN.value).limit(1))
    ).scalar_one_or_none()

    indexed_titles: list[str] = []
    for spec in SAMPLE_DOC_SPECS:
        file_path = sample_dir / spec.filename
        try:
            doc = await ingest_local_file(
                db=session,
                settings=settings,
                embedder=embedder,
                vector_store=vector_store,
                uploaded_by=admin_user,
                file_path=file_path,
                title=spec.title,
                allowed_roles=spec.allowed_roles,
            )
        except ConflictError:
            doc = (
                await session.scalars(
                    select(Document).where(Document.content_hash == corpus_hashes[spec.filename])
                )
            ).one()
        if (
            doc.status != DocumentStatus.INDEXED.value
            or doc.chunk_count < 1
            or await asyncio.to_thread(vector_store.count_by_document_id, doc.id) != doc.chunk_count
        ):
            raise ConflictError(
                f"Demo index is incomplete for {spec.title}. Use a fresh demo workspace."
            )
        indexed_titles.append(f"{doc.title} ({doc.status}, {doc.chunk_count} chunks)")
    return indexed_titles


def isolated_demo_settings(settings: Settings, workspace: Path) -> Settings:
    """Reserve a new workspace without touching an existing database, uploads or vectors."""
    assert_seeding_allowed(settings)
    target = workspace.resolve()
    target.mkdir(exist_ok=False)
    return settings.model_copy(
        update={
            "database_url": f"sqlite+aiosqlite:///{(target / 'demo.db').as_posix()}",
            "upload_dir": str(target / "documents"),
            "chroma_persist_dir": str(target / "chroma"),
        }
    )


def migrate_demo_workspace(settings: Settings) -> None:
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_ROOT,
        env={**os.environ, "DATABASE_URL": settings.database_url, "APP_ENV": settings.app_env},
        check=True,
    )


async def _main(settings: Settings, *, fresh: bool) -> None:
    configure_logging(settings.log_level)
    engine, session_factory = create_engine_and_sessionmaker(settings.database_url)
    embedder = FastEmbedService(
        model_name=settings.embedding_model, cache_dir=settings.embedding_cache_dir_path
    )
    vector_store = ChromaVectorStore(persist_dir=settings.chroma_dir_path)
    try:
        async with session_factory() as session:
            if fresh:
                await seed_demo_users(session, settings)
                await seed_demo_tickets(session, settings)
            results = await seed_sample_documents(
                session=session,
                settings=settings,
                embedder=embedder,
                vector_store=vector_store,
            )
            for line in results:
                logger.info("Sample doc: %s", line)
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fresh-workspace", type=Path, help="Seed a new, unused directory")
    args = parser.parse_args()
    settings = get_settings()
    assert_seeding_allowed(settings)
    if args.fresh_workspace is not None:
        try:
            settings = isolated_demo_settings(settings, args.fresh_workspace)
        except FileExistsError:
            parser.error("--fresh-workspace must name a new directory")
        migrate_demo_workspace(settings)
    asyncio.run(_main(settings, fresh=args.fresh_workspace is not None))


if __name__ == "__main__":
    main()
