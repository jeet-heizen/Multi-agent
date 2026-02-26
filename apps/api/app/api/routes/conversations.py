from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from prisma.models import User

from app.api.deps import get_current_user
from app.schemas.conversations import ConversationCreateRequest, ConversationPublic
from app.schemas.messages import MessageCreateRequest, MessagePublic, coerce_message_role
from app.db.client import prisma
from app.llm.langgraph.supervisor import stream_tokens_from_app
from app.services.chat_run_service import ChatRunError, build_conversation_turn_app
from app.services.conversation_service import ConversationError, create_conversation, get_conversation, list_conversations
from app.services.message_service import MessageError, add_user_message, list_messages

router = APIRouter()


@router.get("", response_model=list[ConversationPublic])
async def get_conversations(current_user: User = Depends(get_current_user)) -> list[ConversationPublic]:
    conversations = await list_conversations(user_id=current_user.id)
    return [
        ConversationPublic(
            id=c.id,
            agentId=c.agentId,
            title=c.title,
            createdAt=c.createdAt,
            updatedAt=c.updatedAt,
        )
        for c in conversations
    ]


@router.post("", response_model=ConversationPublic, status_code=status.HTTP_201_CREATED)
async def post_conversation(
    payload: ConversationCreateRequest,
    current_user: User = Depends(get_current_user),
) -> ConversationPublic:
    try:
        conversation = await create_conversation(
            user_id=current_user.id,
            agent_id=payload.agentId,
            title=payload.title,
        )
    except ConversationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    return ConversationPublic(
        id=conversation.id,
        agentId=conversation.agentId,
        title=conversation.title,
        createdAt=conversation.createdAt,
        updatedAt=conversation.updatedAt,
    )


@router.get("/{conversation_id}", response_model=ConversationPublic)
async def get_conversation_by_id(conversation_id: str, current_user: User = Depends(get_current_user)) -> ConversationPublic:
    conversation = await get_conversation(user_id=current_user.id, conversation_id=conversation_id)
    if conversation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    return ConversationPublic(
        id=conversation.id,
        agentId=conversation.agentId,
        title=conversation.title,
        createdAt=conversation.createdAt,
        updatedAt=conversation.updatedAt,
    )


@router.get("/{conversation_id}/messages", response_model=list[MessagePublic])
async def get_conversation_messages(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
) -> list[MessagePublic]:
    try:
        messages = await list_messages(user_id=current_user.id, conversation_id=conversation_id)
    except MessageError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return [
        MessagePublic(id=m.id, role=coerce_message_role(m.role), content=m.content, createdAt=m.createdAt)
        for m in messages
    ]


@router.post("/{conversation_id}/messages", response_model=MessagePublic, status_code=status.HTTP_201_CREATED)
async def post_user_message(
    conversation_id: str,
    payload: MessageCreateRequest,
    current_user: User = Depends(get_current_user),
) -> MessagePublic:
    try:
        message = await add_user_message(
            user_id=current_user.id,
            conversation_id=conversation_id,
            content=payload.content,
        )
    except MessageError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return MessagePublic(
        id=message.id,
        role=coerce_message_role(message.role),
        content=message.content,
        createdAt=message.createdAt,
    )


@router.post("/{conversation_id}/run")
async def run_chat_turn(
    conversation_id: str,
    payload: MessageCreateRequest,
    current_user: User = Depends(get_current_user),
) -> StreamingResponse:
    try:
        await add_user_message(
            user_id=current_user.id,
            conversation_id=conversation_id,
            content=payload.content,
        )
    except MessageError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))

    try:
        app, input_state = await build_conversation_turn_app(
            user_id=current_user.id, conversation_id=conversation_id
        )
    except ChatRunError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    async def stream():
        acc: list[str] = []
        async for token in stream_tokens_from_app(app, input_state):
            acc.append(token)
            yield f"data: {token}\n\n"
        assistant_text = "".join(acc).strip()
        if assistant_text:
            await prisma.message.create(
                data={"conversationId": conversation_id, "role": "assistant", "content": assistant_text}
            )
        yield "data: [DONE]\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")

