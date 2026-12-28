"""Document ingestion, indexing lifecycle, and safe multi-step deletion service."""

import asyncio
import json
import logging
import uuid
from collections.abc import Callable
from pathlib import Path

from fastapi import UploadFile, status
from sqlalchemy import func, or_, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, ConflictError, ExternalServiceError, NotFoundError
from app.models.document import Document
from app.models.enums import DocumentStatus, DocumentType, UserRole
from app.models.user import User
from app.rag.chunking import chunk_sections
from app.rag.document_loader import extract_sections, read_validated_upload, validate_file_bytes
from app.rag.embedding_service import Embedder
from app.rag.text_processor import compute_sha256
from app.rag.vector_store import VectorStore

logger = logging.getLogger(__name__)


async def _finish_storage_write[**Params, Result](
    write: Callable[Params, Result],
    *args: Params.args,
    **kwargs: Params.kwargs,
) -> Result:
    """Wait for the storage mutation to stop before releasing the lifecycle claim."""
    task = asyncio.create_task(asyncio.to_thread(write, *args, **kwargs))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await asyncio.gather(task, return_exceptions=True)
        raise


def parse_and_validate_allowed_roles(raw_roles: str | list[str] | None) -> list[str]:
    """Validate allowed roles strictly against UserRole enum; Admin always retains access."""
    parsed: list[str] = []
    if raw_roles is None:
        parsed = [role.value for role in UserRole]
    elif isinstance(raw_roles, list):
        parsed = [str(r).strip().lower() for r in raw_roles if str(r).strip()]
    else:
        raw_text = raw_roles.strip()
        if not raw_text:
            parsed = [role.value for role in UserRole]
        elif raw_text.startswith("["):
            try:
                loaded = json.loads(raw_text)
                if not isinstance(loaded, list):
                    raise ValueError("allowed_roles must be a JSON array")
                parsed = [str(r).strip().lower() for r in loaded if str(r).strip()]
            except Exception as exc:
                raise AppError(
                    "Invalid allowed_roles format.",
                    code="validation_error",
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                ) from exc
        else:
            parsed = [item.strip().lower() for item in raw_text.split(",") if item.strip()]

    valid_values = {role.value for role in UserRole}
    invalid = [r for r in parsed if r not in valid_values]
    if invalid:
        raise AppError(
            f"Unsupported role value(s): {', '.join(invalid)}.",
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    role_set = set(parsed)
    role_set.add(UserRole.ADMIN.value)
    return sorted(role_set)


def _safe_storage_path(upload_root: Path, stored_filename: str) -> Path:
    """Resolve storage path strictly inside upload_root to prevent path traversal."""
    root_resolved = upload_root.resolve()
    candidate = (root_resolved / stored_filename).resolve()
    if not candidate.is_relative_to(root_resolved) or candidate == root_resolved:
        raise AppError(
            "Invalid storage file path.",
            code="unsafe_file_path",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    return candidate


def _sanitize_original_filename(filename: str | None, fallback_ext: str) -> str:
    base = Path(filename or f"document.{fallback_ext}").name.strip()
    cleaned = base.replace("\x00", "")[:255]
    return cleaned or f"document.{fallback_ext}"


async def ingest_document_bytes(
    *,
    db: AsyncSession,
    settings: Settings,
    embedder: Embedder,
    vector_store: VectorStore,
    uploaded_by: User | None,
    original_filename: str,
    file_bytes: bytes,
    doc_type: DocumentType,
    title: str | None,
    allowed_roles: list[str],
) -> Document:
    """Validate, deduplicate, persist, extract, chunk, embed, and index a document."""
    content_hash = compute_sha256(file_bytes)
    existing = (
        await db.execute(select(Document).where(Document.content_hash == content_hash))
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError(
            f"Duplicate document detected: '{existing.title}' has identical content."
        )

    safe_orig_name = _sanitize_original_filename(original_filename, doc_type.value)
    clean_title = (title or "").strip() or Path(safe_orig_name).stem[:255]

    # Validate extractability before creating a DB row so empty/corrupted uploads fail fast
    sections = await asyncio.to_thread(extract_sections, file_bytes, doc_type)

    settings.upload_dir_path.mkdir(parents=True, exist_ok=True)
    stored_filename = f"{uuid.uuid4().hex}.{doc_type.value}"
    storage_path = _safe_storage_path(settings.upload_dir_path, stored_filename)
    document = Document(
        title=clean_title[:255],
        original_filename=safe_orig_name,
        stored_filename=stored_filename,
        file_type=doc_type.value,
        file_size_bytes=len(file_bytes),
        content_hash=content_hash,
        allowed_roles=allowed_roles,
        status=DocumentStatus.PROCESSING.value,
        chunk_count=0,
        error_message=None,
        uploaded_by_id=uploaded_by.id if uploaded_by else None,
    )
    db.add(document)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        duplicate = await db.scalar(
            select(Document.title).where(Document.content_hash == content_hash)
        )
        if duplicate is not None:
            raise ConflictError(
                f"Duplicate document detected: '{duplicate}' has identical content."
            ) from None
        raise

    document_id = document.id
    try:
        await _finish_storage_write(storage_path.write_bytes, file_bytes)
        chunks = chunk_sections(
            document_id=document.id,
            document_title=document.title,
            file_type=document.file_type,
            content_hash=document.content_hash,
            allowed_roles=allowed_roles,
            sections=sections,
            chunk_size=settings.rag_chunk_size,
            chunk_overlap=settings.rag_chunk_overlap,
        )
        if not chunks:
            raise AppError(
                "Document produced zero indexable text chunks.",
                code="empty_document",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        texts = [chunk.content for chunk in chunks]
        embeddings = await asyncio.to_thread(embedder.embed_texts, texts)
        await _finish_storage_write(
            vector_store.upsert_chunks, chunks, embeddings, embedding_model=embedder.model_name
        )

        document.status = DocumentStatus.INDEXED.value
        document.chunk_count = len(chunks)
        document.error_message = None
        await db.commit()
        return document
    except (Exception, asyncio.CancelledError) as exc:
        logger.warning("Indexing failed for document %s: %s", document_id, exc.__class__.__name__)
        await db.rollback()
        document = await get_document_by_id(db, document_id)
        if document.status != DocumentStatus.PROCESSING.value:
            # A completed commit may have released the claim before cancellation.
            raise
        try:
            await asyncio.to_thread(vector_store.delete_by_document_id, document_id)
        except Exception:
            logger.warning("Best-effort vector rollback failed for document %s", document.id)

        document.status = DocumentStatus.FAILED.value
        document.chunk_count = 0
        document.error_message = (
            exc.message
            if isinstance(exc, AppError)
            else "Vector indexing failed. Delete and re-upload the document."
        )
        await db.commit()
        if isinstance(exc, asyncio.CancelledError):
            raise
        await db.refresh(document)
        return document


async def upload_and_index_document(
    *,
    db: AsyncSession,
    settings: Settings,
    embedder: Embedder,
    vector_store: VectorStore,
    uploaded_by: User,
    file: UploadFile,
    title: str | None,
    raw_allowed_roles: str | None,
) -> Document:
    """Stream-validate an uploaded file and ingest it into SQLite + ChromaDB."""
    allowed_roles = parse_and_validate_allowed_roles(raw_allowed_roles)
    file_bytes, doc_type = await read_validated_upload(file, max_bytes=settings.max_upload_bytes)
    return await ingest_document_bytes(
        db=db,
        settings=settings,
        embedder=embedder,
        vector_store=vector_store,
        uploaded_by=uploaded_by,
        original_filename=file.filename or f"document.{doc_type.value}",
        file_bytes=file_bytes,
        doc_type=doc_type,
        title=title,
        allowed_roles=allowed_roles,
    )


async def ingest_local_file(
    *,
    db: AsyncSession,
    settings: Settings,
    embedder: Embedder,
    vector_store: VectorStore,
    uploaded_by: User | None,
    file_path: Path,
    title: str,
    allowed_roles: list[str],
) -> Document:
    """Validate and ingest a local file (used for sample policy seeding & tests)."""
    data = file_path.read_bytes()
    doc_type = validate_file_bytes(filename=file_path.name, data=data)
    validated_roles = parse_and_validate_allowed_roles(allowed_roles)
    return await ingest_document_bytes(
        db=db,
        settings=settings,
        embedder=embedder,
        vector_store=vector_store,
        uploaded_by=uploaded_by,
        original_filename=file_path.name,
        file_bytes=data,
        doc_type=doc_type,
        title=title,
        allowed_roles=validated_roles,
    )


async def list_documents(
    db: AsyncSession,
    *,
    q: str | None = None,
    file_type: str | None = None,
    status_filter: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Document], int]:
    """List documents with optional search, file type, and indexing status filters."""
    conditions = []
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        conditions.append(
            or_(
                Document.title.ilike(pattern),
                Document.original_filename.ilike(pattern),
            )
        )
    if file_type and file_type != "all":
        conditions.append(Document.file_type == file_type.lower())
    if status_filter and status_filter != "all":
        conditions.append(Document.status == status_filter.lower())

    count_stmt = select(func.count(Document.id))
    list_stmt = select(Document).order_by(Document.created_at.desc()).limit(limit).offset(offset)
    if conditions:
        count_stmt = count_stmt.where(*conditions)
        list_stmt = list_stmt.where(*conditions)

    total = int((await db.execute(count_stmt)).scalar_one())
    items = list((await db.execute(list_stmt)).scalars().all())
    return items, total


async def get_document_by_id(db: AsyncSession, document_id: str) -> Document:
    doc = (
        await db.execute(select(Document).where(Document.id == document_id))
    ).scalar_one_or_none()
    if doc is None:
        raise NotFoundError("Document not found")
    return doc


async def delete_document_safely(
    *,
    db: AsyncSession,
    settings: Settings,
    vector_store: VectorStore,
    document_id: str,
) -> None:
    """Safe multi-step deletion across ChromaDB, filesystem, and SQLite with retryable state.

    State transitions:
      active/failed/delete_failed -> deleting
        -> ChromaDB delete + verify 0 vectors remaining (on error -> delete_failed)
        -> Filesystem unlink (tolerates missing file; on OSError -> delete_failed)
        -> SQLite row delete
    """
    await db.rollback()
    claimed = await db.execute(
        update(Document)
        .where(
            Document.id == document_id,
            Document.status.not_in(
                [DocumentStatus.PROCESSING.value, DocumentStatus.DELETING.value]
            ),
        )
        .values(status=DocumentStatus.DELETING.value, error_message=None)
    )
    if not isinstance(claimed, CursorResult) or claimed.rowcount != 1:
        await db.rollback()
        await get_document_by_id(db, document_id)
        raise ConflictError("A document operation is already in progress.")
    await db.commit()
    document = await get_document_by_id(db, document_id)

    # Step 1: Delete vectors from ChromaDB and verify cleanup
    try:
        await _finish_storage_write(vector_store.delete_by_document_id, document.id)
        remaining = await asyncio.to_thread(vector_store.count_by_document_id, document.id)
        if remaining > 0:
            raise RuntimeError(f"{remaining} vector chunk(s) remained after deletion.")
    except (Exception, asyncio.CancelledError) as exc:
        logger.error("Vector cleanup failed for document %s: %s", document.id, type(exc).__name__)
        document.status = DocumentStatus.DELETE_FAILED.value
        document.error_message = "Failed to remove document vectors from ChromaDB. Retry deletion."
        await db.commit()
        if isinstance(exc, asyncio.CancelledError):
            raise
        raise ExternalServiceError(document.error_message) from exc

    # Step 2: Remove stored file from local disk (safe canonicalized path)
    try:
        storage_path = _safe_storage_path(settings.upload_dir_path, document.stored_filename)

        await _finish_storage_write(storage_path.unlink, missing_ok=True)
    except (Exception, asyncio.CancelledError) as exc:
        logger.error("File cleanup failed for document %s: %s", document.id, type(exc).__name__)
        document.status = DocumentStatus.DELETE_FAILED.value
        document.error_message = (
            "Vectors removed, but deleting the stored file failed. Retry deletion."
        )
        await db.commit()
        if isinstance(exc, asyncio.CancelledError):
            raise
        raise ExternalServiceError(document.error_message) from exc

    # Step 3: Delete SQLite metadata record only after vector & file cleanup succeed
    await db.delete(document)
    await db.commit()
