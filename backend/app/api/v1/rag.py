"""Role-filtered grounded RAG query endpoint (derives role strictly from session)."""

from functools import partial

from fastapi import APIRouter

from app.api.deps import CsrfProtected, CurrentUser, DbSession, RagPipelineDep
from app.models.enums import UserRole
from app.schemas.rag import CitationRead, RagQueryRequest, RagQueryResponse
from app.services.document_access import check_prompt_documents

router = APIRouter(prefix="/rag", tags=["rag"])


@router.post(
    "/query",
    response_model=RagQueryResponse,
    dependencies=[CsrfProtected],
    summary="Answer a question strictly from authorized indexed knowledge documents",
)
async def query_knowledge_base(
    payload: RagQueryRequest,
    current_user: CurrentUser,
    pipeline: RagPipelineDep,
    db: DbSession,
) -> RagQueryResponse:
    """Run permission-filtered dense retrieval and grounded generation for current_user."""
    authoritative_role = UserRole(current_user.role)
    user_id = current_user.id
    await db.rollback()
    result = await pipeline.answer_question(
        question=payload.question,
        user_role=authoritative_role,
        authorize=partial(check_prompt_documents, db, user_id),
    )
    return RagQueryResponse(
        answer=result.answer,
        citations=[
            CitationRead(
                index=c.index,
                document_id=c.document_id,
                document_title=c.document_title,
                page_or_section=c.page_or_section,
                snippet=c.snippet,
            )
            for c in result.citations
        ],
        abstained=result.abstained,
        retrieved_count=result.retrieved_count,
        model_used=result.model_used,
    )
