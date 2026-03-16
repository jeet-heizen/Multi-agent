from prisma.models import Conversation

from app.db.client import prisma
from app.services.agent_service import get_agent


class ConversationError(Exception):
    pass


async def list_conversations(*, user_id: str) -> list[Conversation]:
    return await prisma.conversation.find_many(where={"userId": user_id}, order={"updatedAt": "desc"})


async def get_conversation(*, user_id: str, conversation_id: str) -> Conversation | None:
    conversation = await prisma.conversation.find_unique(where={"id": conversation_id})
    if conversation is None or conversation.userId != user_id:
        return None
    return conversation


async def create_conversation(*, user_id: str, agent_id: str, title: str | None, channel: str = "web") -> Conversation:
    agent = await get_agent(user_id=user_id, agent_id=agent_id)
    if agent is None:
        raise ConversationError("Agent not found")

    return await prisma.conversation.create(data={"userId": user_id, "agentId": agent_id, "title": title, "channel": channel})


async def rename_conversation(*, user_id: str, conversation_id: str, title: str) -> Conversation:
    conversation = await get_conversation(user_id=user_id, conversation_id=conversation_id)
    if conversation is None:
        raise ConversationError("Conversation not found")
    return await prisma.conversation.update(where={"id": conversation_id}, data={"title": title})


async def delete_conversation(*, user_id: str, conversation_id: str) -> None:
    conversation = await get_conversation(user_id=user_id, conversation_id=conversation_id)
    if conversation is None:
        raise ConversationError("Conversation not found")

    # Clean up uploaded attachment files before deleting messages
    from app.services.message_service import extract_attachments
    from app.api.routes.uploads import delete_upload_file

    messages = await prisma.message.find_many(where={"conversationId": conversation_id})
    for msg in messages:
        for att in extract_attachments(msg):
            delete_upload_file(user_id, att.get("id", ""))

    await prisma.message.delete_many(where={"conversationId": conversation_id})
    await prisma.conversation.delete(where={"id": conversation_id})

    from app.services.conversation_index_service import delete_conversation_from_index
    await delete_conversation_from_index(conversation_id=conversation_id)

