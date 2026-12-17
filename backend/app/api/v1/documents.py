"""Admin-only Knowledge Base endpoints for upload, listing, inspection, and safe deletion."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status

from app.api.deps import (
    CsrfProtected,
    DbSession,
    EmbedderDep,
    SettingsDep,
    VectorStoreDep,
    require_roles,
)
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.domain import DocumentListResponse, DocumentRead
from app.services.document_service import (
    delete_document_safely,
    get_document_by_id,
    list_documents,
    upload_and_index_document,
)

router = APIRouter(prefix="/documents", tags=["documents"])

AdminUser = Annotated[User, Depends(require_roles(UserRole.ADMIN))]


@router.get(
    "",
    response_model=DocumentListResponse,
    summary="List uploaded knowledge-base documents (Administrator only)",
)
async def list_knowledge_documents(
    _admin: AdminUser,
    db: DbSession,
    q: str | None = Query(default=None, max_length=200),
    file_type: str | None = Query(default=None, max_length=16),
    status_filter: str | None = Query(default=None, alias="status", max_length=32),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> DocumentListResponse:
    items, total = await list_documents(
        db,
        q=q,
        file_type=file_type,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )
    return DocumentListResponse(
        items=[DocumentRead.model_validate(doc) for doc in items],
        total=total,
    )


@router.post(
    "",
    response_model=DocumentRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[CsrfProtected],
    summary="Upload and index a PDF, DOCX, or TXT document (Administrator only)",
)
async def upload_knowledge_document(
    admin: AdminUser,
    db: DbSession,
    settings: SettingsDep,
    embedder: EmbedderDep,
    vector_store: VectorStoreDep,
    file: Annotated[UploadFile, File(...)],
    title: Annotated[str | None, Form()] = None,
    allowed_roles: Annotated[str | None, Form()] = None,
) -> DocumentRead:
    doc = await upload_and_index_document(
        db=db,
        settings=settings,
        embedder=embedder,
        vector_store=vector_store,
        uploaded_by=admin,
        file=file,
        title=title,
        raw_allowed_roles=allowed_roles,
    )
    return DocumentRead.model_validate(doc)


@router.get(
    "/{document_id}",
    response_model=DocumentRead,
    summary="Get document metadata and indexing status (Administrator only)",
)
async def get_knowledge_document(
    document_id: str,
    _admin: AdminUser,
    db: DbSession,
) -> DocumentRead:
    doc = await get_document_by_id(db, document_id)
    return DocumentRead.model_validate(doc)


@router.delete(
    "/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[CsrfProtected],
    summary="Safely delete document vectors, stored file, and metadata (supports retry)",
)
async def delete_knowledge_document(
    document_id: str,
    _admin: AdminUser,
    db: DbSession,
    settings: SettingsDep,
    vector_store: VectorStoreDep,
) -> Response:
    await delete_document_safely(
        db=db,
        settings=settings,
        vector_store=vector_store,
        document_id=document_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
