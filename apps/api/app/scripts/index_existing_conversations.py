"""
One-time migration script to index all existing conversation messages into Qdrant.

Run from the apps/api directory:
    python -m app.scripts.index_existing_conversations

Safe to re-run: uses deterministic point IDs (uuid5 of message ID), so
re-indexing a message is an idempotent upsert, not a duplicate.

Progress is tracked in the DataStore table under the key
"conv_index_migration_cursor" so the script can resume from where it
left off if interrupted.
"""
from __future__ import annotations

import asyncio
import json
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


async def _run() -> None:
    from app.db.client import prisma
    from app.services.conversation_index_service import index_message

    await prisma.connect()
    logger.info("Connected to database.")

    # Load resume cursor
    cursor_ns = "conv_index"
    cursor_key = "migration_cursor"
    cursor_record = await prisma.datastore.find_first(
        where={"namespace": cursor_ns, "key": cursor_key}
    )
    last_conversation_id: str | None = None
    if cursor_record:
        try:
            raw = cursor_record.value
            data: dict = json.loads(raw) if isinstance(raw, str) else (raw if isinstance(raw, dict) else {})
            last_conversation_id = data.get("last_conversation_id")
        except Exception:
            pass

    if last_conversation_id:
        logger.info("Resuming from after conversation: %s", last_conversation_id)

    # Fetch all users
    users = await prisma.user.find_many()
    logger.info("Found %d users to process.", len(users))

    total_messages = 0
    found_cursor = last_conversation_id is None  # if no cursor, start from beginning

    for user in users:
        conversations = await prisma.conversation.find_many(
            where={"userId": user.id},
            order={"createdAt": "asc"},
        )
        logger.info("User %s: %d conversations", user.id, len(conversations))

        for conv in conversations:
            # Skip conversations already processed before the cursor
            if not found_cursor:
                if conv.id == last_conversation_id:
                    found_cursor = True
                continue  # skip this conversation (already indexed)

            messages = await prisma.message.find_many(
                where={"conversationId": conv.id},
                order={"createdAt": "asc"},
            )

            for msg in messages:
                try:
                    await index_message(
                        message_id=msg.id,
                        content=msg.content,
                        role=msg.role,
                        conversation_id=conv.id,
                        user_id=user.id,
                        agent_id=getattr(conv, "agentId", None),
                        channel=getattr(conv, "channel", "web") or "web",
                        created_at=msg.createdAt,
                        title=getattr(conv, "title", None),
                    )
                    total_messages += 1
                except Exception as exc:
                    logger.warning("Failed to index message %s: %s", msg.id, exc)

            logger.info("  Indexed conversation %s (%d messages)", conv.id, len(messages))

            # Save cursor after each conversation
            # prisma-client-py requires Json fields to be passed as json.dumps strings
            cursor_value = json.dumps({"last_conversation_id": conv.id})
            if cursor_record:
                await prisma.datastore.update(
                    where={"id": cursor_record.id},
                    data={"value": cursor_value},
                )
            else:
                cursor_record = await prisma.datastore.create(
                    data={"userId": user.id, "namespace": cursor_ns, "key": cursor_key, "value": cursor_value}
                )

            # Light throttle to avoid hammering OpenAI embeddings rate limits
            await asyncio.sleep(0.05)

    logger.info("Done. Indexed %d messages total.", total_messages)

    # Clear cursor on success
    if cursor_record:
        await prisma.datastore.delete(where={"id": cursor_record.id})

    await prisma.disconnect()


def main() -> None:
    asyncio.run(_run())


if __name__ == "__main__":
    main()
