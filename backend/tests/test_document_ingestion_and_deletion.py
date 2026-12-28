"""Tests for PDF/DOCX/TXT ingestion, upload security, chunking, indexing errors, and safe delete."""

from pathlib import Path
from unittest.mock import patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import REPO_ROOT, Settings
from app.db.seed_sample_docs import ensure_binary_sample_docs
from app.models.document import Document
from app.models.enums import DocumentStatus, DocumentType
from app.rag.chunking import chunk_sections
from app.rag.document_loader import extract_sections
from app.rag.vector_store import ChromaVectorStore
from tests.conftest import login_client
from tests.fakes import DeterministicTestEmbedder

SAMPLE_DIR = REPO_ROOT / "data" / "sample_docs"


def test_pdf_docx_and_txt_extraction_preserves_provenance() -> None:
    ensure_binary_sample_docs(SAMPLE_DIR)

    pdf_sections = extract_sections(
        (SAMPLE_DIR / "02_leave_policy.pdf").read_bytes(), DocumentType.PDF
    )
    assert len(pdf_sections) == 3
    assert pdf_sections[0].page_or_section == "Page 1"
    assert "20 paid annual leave days" in pdf_sections[0].text
    assert pdf_sections[1].page_or_section == "Page 2"
    assert "8 paid casual leave days" in pdf_sections[1].text

    docx_sections = extract_sections(
        (SAMPLE_DIR / "03_reimbursement_policy.docx").read_bytes(), DocumentType.DOCX
    )
    combined_docx = "\n".join(s.text for s in docx_sections)
    assert "15 business days" in combined_docx
    assert "$65 per day" in combined_docx
    assert any(s.page_or_section.startswith("Table") for s in docx_sections)

    txt_sections = extract_sections(
        (SAMPLE_DIR / "01_employee_handbook.txt").read_bytes(), DocumentType.TXT
    )
    assert any("Working hours" in s.page_or_section for s in txt_sections)
    assert "9:00 AM to 5:30 PM" in "\n".join(s.text for s in txt_sections)


def test_chunking_preserves_metadata_and_bounds() -> None:
    sections = extract_sections(
        (SAMPLE_DIR / "01_employee_handbook.txt").read_bytes(), DocumentType.TXT
    )
    chunks = chunk_sections(
        document_id="doc-123",
        document_title="Employee Handbook",
        file_type="txt",
        content_hash="abc123",
        allowed_roles=["employee", "admin"],
        sections=sections,
        chunk_size=300,
        chunk_overlap=50,
    )
    assert len(chunks) >= 3
    for idx, chunk in enumerate(chunks):
        assert chunk.document_id == "doc-123"
        assert chunk.chunk_index == idx
        assert "Document: Employee Handbook | Location:" in chunk.content
        assert len(chunk.raw_excerpt) <= 320
        assert set(chunk.allowed_roles) == {"admin", "employee"}


@pytest.mark.asyncio
async def test_upload_validation_rejects_invalid_oversized_and_duplicate_files(
    app_instance,
    client: AsyncClient,
    test_settings: Settings,
    seeded_db: None,
) -> None:
    app_instance.state.embedder = DeterministicTestEmbedder()
    csrf = await login_client(client, email="admin@operiq.example.com")

    # 1. Unsupported extension
    bad_ext = await client.post(
        "/api/v1/documents",
        files={"file": ("script.exe", b"MZ\x90\x00", "application/octet-stream")},
        headers={"X-CSRF-Token": csrf},
    )
    assert bad_ext.status_code == 415

    # 2. Spoofed PDF extension containing plain HTML/script bytes
    spoofed_pdf = await client.post(
        "/api/v1/documents",
        files={"file": ("fake.pdf", b"<html><script>alert(1)</script></html>", "application/pdf")},
        headers={"X-CSRF-Token": csrf},
    )
    assert spoofed_pdf.status_code == 415

    # 3. Corrupted DOCX (invalid zip)
    bad_docx = await client.post(
        "/api/v1/documents",
        files={
            "file": (
                "broken.docx",
                b"PK\x03\x04not-a-real-zip-archive",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert bad_docx.status_code == 400

    # 4. Empty file
    empty_txt = await client.post(
        "/api/v1/documents",
        files={"file": ("empty.txt", b"", "text/plain")},
        headers={"X-CSRF-Token": csrf},
    )
    assert empty_txt.status_code == 400

    # 5. Streaming size cap enforcement (set limit to 1 MB and send 1.1 MB)
    app_instance.state.settings.max_upload_size_mb = 1
    oversized = await client.post(
        "/api/v1/documents",
        files={"file": ("huge.txt", b"A" * (1024 * 1024 + 1024), "text/plain")},
        headers={"X-CSRF-Token": csrf},
    )
    assert oversized.status_code == 413
    app_instance.state.settings.max_upload_size_mb = 10

    # 6. Path traversal filename neutralized + randomized storage filename + duplicate rejection
    valid_bytes = b"# Policy\nEmployees get 20 annual leave days per year."
    first = await client.post(
        "/api/v1/documents",
        files={"file": ("../../etc/passwd.txt", valid_bytes, "text/plain")},
        data={"title": "Leave Test", "allowed_roles": '["employee"]'},
        headers={"X-CSRF-Token": csrf},
    )
    assert first.status_code == 201, first.text
    doc_data = first.json()
    assert doc_data["status"] == "indexed"
    assert doc_data["chunk_count"] >= 1
    assert set(doc_data["allowed_roles"]) == {"admin", "employee"}

    # Confirm stored file lives inside upload_dir with randomized UUID name
    stored_files = list(test_settings.upload_dir_path.iterdir())
    assert len(stored_files) == 1
    assert "passwd" not in stored_files[0].name

    # Duplicate upload with identical content -> 409 Conflict
    duplicate = await client.post(
        "/api/v1/documents",
        files={"file": ("different_name.txt", valid_bytes, "text/plain")},
        headers={"X-CSRF-Token": csrf},
    )
    assert duplicate.status_code == 409


@pytest.mark.asyncio
async def test_failed_indexing_marks_failed_without_premature_indexed_status(
    app_instance,
    client: AsyncClient,
    seeded_db: None,
) -> None:
    app_instance.state.embedder = DeterministicTestEmbedder()
    csrf = await login_client(client, email="admin@operiq.example.com")

    with patch.object(
        app_instance.state.vector_store,
        "upsert_chunks",
        side_effect=RuntimeError("Simulated ChromaDB disk error"),
    ):
        resp = await client.post(
            "/api/v1/documents",
            files={"file": ("policy.txt", b"Company remote policy details.", "text/plain")},
            data={"title": "Failing Index Doc"},
            headers={"X-CSRF-Token": csrf},
        )
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == DocumentStatus.FAILED.value
    assert body["chunk_count"] == 0
    assert body["error_message"] is not None
    assert app_instance.state.vector_store.count_by_document_id(body["id"]) == 0


@pytest.mark.asyncio
async def test_safe_deletion_and_failure_recovery_retry(
    app_instance,
    client: AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
    seeded_db: None,
) -> None:
    app_instance.state.embedder = DeterministicTestEmbedder()
    csrf = await login_client(client, email="admin@operiq.example.com")

    upload_resp = await client.post(
        "/api/v1/documents",
        files={"file": ("delete_me.txt", b"Temporary policy content for deletion.", "text/plain")},
        data={"title": "Delete Me Policy"},
        headers={"X-CSRF-Token": csrf},
    )
    assert upload_resp.status_code == 201
    doc_id = upload_resp.json()["id"]
    assert app_instance.state.vector_store.count_by_document_id(doc_id) >= 1

    # Simulate vector store failure during delete -> delete_failed, row preserved
    with patch.object(
        app_instance.state.vector_store,
        "delete_by_document_id",
        side_effect=RuntimeError("ChromaDB lock error"),
    ):
        failed_del = await client.delete(
            f"/api/v1/documents/{doc_id}",
            headers={"X-CSRF-Token": csrf},
        )
    assert failed_del.status_code == 502

    db_session.expire_all()
    doc_row = (await db_session.execute(select(Document).where(Document.id == doc_id))).scalar_one()
    assert doc_row.status == DocumentStatus.DELETE_FAILED.value
    assert doc_row.error_message is not None

    # Retry deletion after ChromaDB recovers -> succeeds cleanly with zero orphaned vectors or files
    retry_del = await client.delete(
        f"/api/v1/documents/{doc_id}",
        headers={"X-CSRF-Token": csrf},
    )
    assert retry_del.status_code == 204
    assert app_instance.state.vector_store.count_by_document_id(doc_id) == 0
    assert list(test_settings.upload_dir_path.iterdir()) == []
    assert (await client.get(f"/api/v1/documents/{doc_id}")).status_code == 404


def test_chromadb_persistence_survives_client_reinitialization(tmp_path: Path) -> None:
    embedder = DeterministicTestEmbedder()
    persist_dir = tmp_path / "persisted_chroma"
    store1 = ChromaVectorStore(persist_dir=persist_dir)

    sections = extract_sections(
        (SAMPLE_DIR / "04_onboarding_policy.txt").read_bytes(), DocumentType.TXT
    )
    chunks = chunk_sections(
        document_id="doc-persist-1",
        document_title="Onboarding Guide",
        file_type="txt",
        content_hash="hash-persist-1",
        allowed_roles=["employee", "admin"],
        sections=sections,
    )
    store1.upsert_chunks(
        chunks,
        embedder.embed_texts([c.content for c in chunks]),
        embedding_model=embedder.model_name,
    )

    # Open a brand-new PersistentClient pointing to the same directory
    store2 = ChromaVectorStore(persist_dir=persist_dir)
    assert store2.count_by_document_id("doc-persist-1") == len(chunks)
