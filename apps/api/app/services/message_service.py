from prisma.models import Message

from app.db.client import prisma
from app.services.conversation_service import get_conversation


class MessageError(Exception):
    pass


async def list_messages(*, user_id: str, conversation_id: str) -> list[Message]:
    conversation = await get_conversation(user_id=user_id, conversation_id=conversation_id)
    if conversation is None:
        raise MessageError("Conversation not found")
    return await prisma.message.find_many(
        where={"conversationId": conversation_id},
        order={"createdAt": "asc"},
    )


async def add_user_message(*, user_id: str, conversation_id: str, content: str) -> Message:
    conversation = await get_conversation(user_id=user_id, conversation_id=conversation_id)
    if conversation is None:
        raise MessageError("Conversation not found")
    msg = await prisma.message.create(
        data={"conversationId": conversation_id, "role": "user", "content": content}
    )
    return msg

