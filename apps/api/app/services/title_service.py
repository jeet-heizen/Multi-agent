from __future__ import annotations

import logging

from langchain_core.messages import HumanMessage, SystemMessage

from app.db.client import prisma
from app.llm.langgraph.model import build_reviewer_model
from app.core.settings import settings

logger = logging.getLogger(__name__)

_TITLE_SYSTEM_PROMPT = """\
Generate a short, descriptive title (max 6 words) for a chat conversation based on the user's first message.
Reply with ONLY the title text. No quotes, no punctuation at the end, no explanation."""


async def generate_title(
    *,
    conversation_id: str,
    user_message: str,
    usage_tracker: object | None = None,
) -> str | None:
    """Generate and save a title for a conversation. Returns the title or None on failure."""
    try:
        callbacks = None
        if usage_tracker is not None:
            from app.llm.langgraph.usage_tracker import RunUsageTracker

            if isinstance(usage_tracker, RunUsageTracker):
                callbacks = [
                    usage_tracker.handler(provider="openai", model=settings.REVIEWER_MODEL)
                ]

        model = build_reviewer_model(callbacks=callbacks)
        result = await model.ainvoke(
            [
                SystemMessage(content=_TITLE_SYSTEM_PROMPT),
                HumanMessage(content=user_message),
            ]
        )
        title = result.content if isinstance(result.content, str) else str(result.content)
        title = title.strip().strip('"').strip("'")
        if not title:
            return None

        await prisma.conversation.update(
            where={"id": conversation_id},
            data={"title": title},
        )
        return title
    except Exception:
        logger.exception("Failed to generate conversation title")
        return None
