from __future__ import annotations

import logging
from datetime import datetime, timezone

from telegram import Bot

from app.db.client import prisma
from app.llm.langgraph.supervisor import stream_events_from_app
from app.services.chat_channel_service import ChatChannelError, get_channel_secret_value
from app.services.chat_run_service import ChatRunError, build_conversation_turn_app
from app.llm.langgraph.usage_tracker import RunUsageTracker
from app.services.usage_service import log_usage
from app.utils.telegram_format import md_to_telegram_html, chunk_message

logger = logging.getLogger(__name__)


class ChatRouterError(Exception):
    pass


async def _get_or_create_conversation(
    *,
    user_id: str,
    source: str,
    channel_id: str,
    external_chat_id: str | None = None,
):
    """Return an existing conversation for this external chat, or create one.

    We look for a conversation whose title matches the channel+chat combo so
    that follow-up messages land in the same thread and the agent has history.
    """
    main_agent = await prisma.agent.find_first(where={"userId": user_id, "kind": "main"})
    if main_agent is None:
        raise ChatRouterError("Main agent not found for user.")

    # Build a stable title that uniquely identifies this external chat thread.
    chat_suffix = f":{external_chat_id}" if external_chat_id else ""
    title = f"[{source}] Chat channel {channel_id}{chat_suffix}"

    # Try to find an existing conversation with this title.
    existing = await prisma.conversation.find_first(
        where={"userId": user_id, "agentId": main_agent.id, "title": title},
        order={"createdAt": "desc"},
    )
    if existing is not None:
        return existing

    conversation = await prisma.conversation.create(
        data={"userId": user_id, "agentId": main_agent.id, "title": title, "channel": source}
    )
    return conversation


async def route_incoming_message(
    *,
    user_id: str,
    source: str,
    channel_id: str,
    text: str,
    external_chat_id: str | None = None,
) -> str:
    """Route an inbound external message into a conversation and return assistant reply."""
    conversation = await _get_or_create_conversation(
        user_id=user_id,
        source=source,
        channel_id=channel_id,
        external_chat_id=external_chat_id,
    )

    await prisma.message.create(
        data={"conversationId": conversation.id, "role": "user", "content": text}
    )

    usage = RunUsageTracker()
    try:
        app, input_state = await build_conversation_turn_app(
            user_id=user_id,
            conversation_id=conversation.id,
            usage_tracker=usage,
        )
    except ChatRunError as exc:
        raise ChatRouterError(str(exc)) from exc

    acc: list[str] = []
    async for ev in stream_events_from_app(app, input_state):
        if ev.get("type") == "token":
            acc.append(ev["value"])

    assistant_text = "".join(acc).strip()
    if assistant_text:
        await prisma.message.create(
            data={
                "conversationId": conversation.id,
                "role": "assistant",
                "content": assistant_text,
            }
        )

        try:
            for totals in usage.grouped().values():
                await log_usage(
                    user_id=user_id,
                    provider=totals.provider,
                    model=totals.model,
                    input_tokens=totals.input_tokens,
                    output_tokens=totals.output_tokens,
                    conversation_id=conversation.id,
                    agent_id=conversation.agentId,
                    reason="chat",
                )
        except Exception:
            logger.exception("Failed to log token usage for routed chat")

        # For Telegram sources, proactively send the assistant reply back
        # to the originating chat using the configured ChatChannel.
        if source == "telegram" and external_chat_id:
            try:
                bot_token = await get_channel_secret_value(
                    user_id=user_id, channel_id=channel_id, key="telegramBotToken"
                )
                if not bot_token:
                    raise ChatChannelError("Telegram bot token not configured.")
                bot = Bot(token=bot_token)

                # Convert markdown to Telegram HTML and chunk if needed
                formatted = md_to_telegram_html(assistant_text)
                chunks = chunk_message(formatted)
                logger.info(
                    "Telegram reply: original=%r formatted=%r",
                    assistant_text[:200],
                    formatted[:200],
                )

                for chunk in chunks:
                    try:
                        await bot.send_message(
                            chat_id=external_chat_id,
                            text=chunk,
                            parse_mode="HTML",
                        )
                    except Exception as html_err:
                        # Fallback to plain text if HTML parsing fails
                        logger.warning(
                            "Telegram HTML parse failed, falling back to plain text: %s  chunk=%r",
                            html_err,
                            chunk[:200],
                        )
                        plain_chunks = chunk_message(assistant_text)
                        for pc in plain_chunks:
                            await bot.send_message(chat_id=external_chat_id, text=pc)
                        break
            except ChatChannelError:
                # Channel misconfiguration; ignore for now.
                pass
            except Exception:
                # Network or Telegram API issue; ignore so webhook still returns OK.
                logger.exception("Failed to send Telegram reply")
                pass

    return assistant_text
