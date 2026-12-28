"""User-scoped conversation and grounded chat message endpoints."""

from fastapi import APIRouter, Query, Response, status

from app.api.deps import CsrfProtected, CurrentUser, DbSession, RagPipelineDep
from app.schemas.conversation import (
    ConversationCreate,
    ConversationDetailRead,
    ConversationListResponse,
    ConversationRead,
    MessageCreate,
    SendMessageResponse,
)
from app.services.conversation_service import (
    create_user_conversation,
    delete_user_conversation,
    get_user_conversation,
    list_user_conversations,
    read_visible_messages,
    send_conversation_message,
    start_conversation_with_message,
)

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.get(
    "",
    response_model=ConversationListResponse,
    summary="List conversations owned by the authenticated user",
)
async def list_conversations(
    current_user: CurrentUser,
    db: DbSession,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> ConversationListResponse:
    items, total = await list_user_conversations(db, current_user, limit=limit, offset=offset)
    return ConversationListResponse(
        items=[ConversationRead.model_validate(item) for item in items],
        total=total,
    )


@router.post(
    "",
    response_model=ConversationRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[CsrfProtected],
    summary="Create a new empty conversation owned by the authenticated user",
)
async def create_conversation(
    payload: ConversationCreate,
    current_user: CurrentUser,
    db: DbSession,
) -> ConversationRead:
    conversation = await create_user_conversation(db, current_user, title=payload.title)
    return ConversationRead.model_validate(conversation)


@router.post(
    "/start",
    response_model=SendMessageResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[CsrfProtected],
    summary="Run grounded RAG and atomically create a conversation with its first turn",
)
async def start_conversation(
    payload: MessageCreate,
    current_user: CurrentUser,
    db: DbSession,
    pipeline: RagPipelineDep,
) -> SendMessageResponse:
    turn = await start_conversation_with_message(
        db=db,
        user=current_user,
        pipeline=pipeline,
        content=payload.content,
    )
    user_message, assistant_message = await read_visible_messages(
        db, turn.conversation.user_id, [turn.user_message, turn.assistant_message]
    )
    return SendMessageResponse(
        conversation=ConversationRead.model_validate(turn.conversation),
        user_message=user_message,
        assistant_message=assistant_message,
        retrieved_count=turn.retrieved_count,
        model_used=turn.model_used,
    )


@router.get(
    "/{conversation_id}",
    response_model=ConversationDetailRead,
    summary="Fetch a user-owned conversation and its messages",
)
async def get_conversation(
    conversation_id: str,
    current_user: CurrentUser,
    db: DbSession,
    response: Response,
) -> ConversationDetailRead:
    conversation = await get_user_conversation(db, current_user, conversation_id)
    response.headers["Cache-Control"] = "private, no-store"
    return ConversationDetailRead(
        **ConversationRead.model_validate(conversation).model_dump(),
        messages=await read_visible_messages(db, current_user.id, conversation.messages),
    )


@router.post(
    "/{conversation_id}/messages",
    response_model=SendMessageResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[CsrfProtected],
    summary="Submit a follow-up question in an owned conversation and persist both messages",
)
async def post_conversation_message(
    conversation_id: str,
    payload: MessageCreate,
    current_user: CurrentUser,
    db: DbSession,
    pipeline: RagPipelineDep,
) -> SendMessageResponse:
    turn = await send_conversation_message(
        db=db,
        user=current_user,
        pipeline=pipeline,
        conversation_id=conversation_id,
        content=payload.content,
    )
    user_message, assistant_message = await read_visible_messages(
        db, turn.conversation.user_id, [turn.user_message, turn.assistant_message]
    )
    return SendMessageResponse(
        conversation=ConversationRead.model_validate(turn.conversation),
        user_message=user_message,
        assistant_message=assistant_message,
        retrieved_count=turn.retrieved_count,
        model_used=turn.model_used,
    )


@router.delete(
    "/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[CsrfProtected],
    summary="Delete a user-owned conversation",
)
async def delete_conversation(
    conversation_id: str,
    current_user: CurrentUser,
    db: DbSession,
) -> Response:
    await delete_user_conversation(db, current_user, conversation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
