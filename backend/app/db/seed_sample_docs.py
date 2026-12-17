"""Synthetic demonstration company policy generator and idempotent RAG seeder.

Run from backend directory:
    python -m app.db.seed_sample_docs
"""

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from docx import Document as DocxDocument
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import REPO_ROOT, Settings, get_settings
from app.core.errors import ConflictError
from app.core.logging import configure_logging
from app.db.seed import assert_seeding_allowed
from app.db.session import create_engine_and_sessionmaker
from app.models.enums import UserRole
from app.models.user import User
from app.rag.embedding_service import Embedder, FastEmbedService
from app.rag.vector_store import ChromaVectorStore, VectorStore
from app.services.document_service import ingest_local_file

logger = logging.getLogger(__name__)
SAMPLE_DOCS_DIR = REPO_ROOT / "data" / "sample_docs"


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
)


def ensure_binary_sample_docs(sample_dir: Path = SAMPLE_DOCS_DIR) -> None:
    """Create the synthetic demonstration PDF and DOCX policy files if missing."""
    sample_dir.mkdir(parents=True, exist_ok=True)

    pdf_path = sample_dir / "02_leave_policy.pdf"
    if not pdf_path.exists():
        pdf = pymupdf.open()
        page1 = pdf.new_page()
        page1.insert_text(
            (54, 60),
            "SYNTHETIC DEMONSTRATION DOCUMENT - NEXUS CORP LEAVE POLICY\n\n"
            "1. Annual Leave Entitlement\n"
            "Full-time employees are entitled to 20 paid annual leave days per calendar year,\n"
            "accrued monthly at 1.67 days per month. Employees must submit annual leave\n"
            "requests in the HR portal at least 10 business days in advance for trips\n"
            "lasting 5 or more consecutive working days.\n\n"
            "Up to 5 unused annual leave days may be carried over into Q1 of the following\n"
            "calendar year. Any carried-over balance not used by March 31 expires.",
            fontsize=11,
        )
        page2 = pdf.new_page()
        page2.insert_text(
            (54, 60),
            "2. Casual Leave and Sick Leave\n"
            "Employees receive 8 paid casual leave days per calendar year for personal errands\n"
            "or short-notice absences. Casual leave may be taken up to 2 consecutive days at\n"
            "a time and does not carry over to the next year.\n\n"
            "Employees also receive 10 paid sick leave days annually. Absences exceeding\n"
            "3 consecutive working days due to illness require a medical certificate uploaded\n"
            "to HR within 48 hours of returning to work.",
            fontsize=11,
        )
        pdf.save(str(pdf_path))
        pdf.close()

    docx_path = sample_dir / "03_reimbursement_policy.docx"
    if not docx_path.exists():
        doc = DocxDocument()
        doc.add_heading("Nexus Corp Expense Reimbursement Policy (Synthetic Demo)", level=1)
        doc.add_paragraph(
            "SYNTHETIC DEMONSTRATION DOCUMENT — FOR NEXUS AI MVP TESTING ONLY. "
            "Employees may claim reimbursement for pre-approved business expenses incurred "
            "during official travel, client meetings, or approved equipment purchases."
        )
        doc.add_heading("Submission Procedure and Deadlines", level=2)
        doc.add_paragraph(
            "Submit itemized digital receipts through the Finance Expense Form within 15 business "
            "days of the transaction date. Claims submitted after 30 calendar days require VP "
            "Finance exception sign-off. Approved reimbursements are paid in the next monthly "
            "payroll cycle."
        )
        doc.add_heading("Reimbursement Limits by Category", level=2)
        table = doc.add_table(rows=4, cols=3)
        rows = [
            ("Category", "Maximum Limit", "Approval Required"),
            ("Business Meals", "$65 per day", "Direct Manager"),
            ("Domestic Hotel Lodging", "$220 per night", "Direct Manager"),
            ("Home Office Ergonomics", "$500 one-time", "Manager + IT/HR"),
        ]
        for row_idx, row_vals in enumerate(rows):
            for col_idx, val in enumerate(row_vals):
                table.cell(row_idx, col_idx).text = val
        doc.save(str(docx_path))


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
    admin_user = (
        await session.execute(select(User).where(User.role == UserRole.ADMIN.value).limit(1))
    ).scalar_one_or_none()

    indexed_titles: list[str] = []
    for spec in SAMPLE_DOC_SPECS:
        file_path = sample_dir / spec.filename
        if not file_path.exists():
            logger.warning("Sample document missing: %s", file_path)
            continue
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
            indexed_titles.append(f"{doc.title} ({doc.status}, {doc.chunk_count} chunks)")
        except ConflictError:
            indexed_titles.append(f"{spec.title} (already indexed)")
    return indexed_titles


async def _main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    engine, session_factory = create_engine_and_sessionmaker(settings.database_url)
    embedder = FastEmbedService(model_name=settings.embedding_model)
    vector_store = ChromaVectorStore(persist_dir=settings.chroma_dir_path)
    try:
        async with session_factory() as session:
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


if __name__ == "__main__":
    asyncio.run(_main())
