from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from prisma.models import ChatChannel
from telegram import Bot

from app.core.settings import settings
from app.db.client import prisma
from app.utils.crypto import decrypt_str, derive_aes256_key, encrypt_str
from app.schemas.chat_channels import ChatChannelCreateRequest, ChatChannelUpdateRequest


class ChatChannelError(Exception):
    pass


def _encrypt(value: str) -> str:
    aes_key = derive_aes256_key(settings.APP_SECRET_KEY)
    return encrypt_str(key=aes_key, plaintext=value)


def _decrypt(value: str) -> str:
    aes_key = derive_aes256_key(settings.APP_SECRET_KEY)
    return decrypt_str(key=aes_key, packed_b64=value)


async def list_chat_channels(*, user_id: str) -> list[ChatChannel]:
    return await prisma.chatchannel.find_many(where={"userId": user_id}, order={"createdAt": "asc"})


async def create_chat_channel(*, user_id: str, payload: ChatChannelCreateRequest) -> ChatChannel:
    kind = payload.kind

    # Basic validation of required credential fields by kind.
    secret_values: dict[str, str] = {}

    if kind == "telegram":
        if not payload.telegramBotToken:
            raise ChatChannelError("telegramBotToken is required for Telegram channels.")
        secret_values["telegramBotToken"] = payload.telegramBotToken
        # Default chat id is optional; store it only if provided.
        if payload.telegramChatId:
            secret_values["telegramChatId"] = payload.telegramChatId
        # Per-channel webhook token used for validating inbound webhooks.
        # This is exposed to the user via the public API so they can configure
        # their Telegram bot webhook URL.
        import secrets as py_secrets

        webhook_token = py_secrets.token_urlsafe(32)
    elif kind == "discord":
        if not payload.discordWebhookUrl:
            raise ChatChannelError("discordWebhookUrl is required for Discord channels.")
        secret_values["discordWebhookUrl"] = payload.discordWebhookUrl
    else:
        raise ChatChannelError(f"Unsupported chat channel kind: {kind}")

    data: dict[str, Any] = {
        "userId": user_id,
        "kind": kind,
        "displayName": payload.displayName,
        "isEnabled": payload.isEnabled,
    }
    if kind == "telegram":
        data["webhookToken"] = webhook_token

    channel = await prisma.chatchannel.create(data=data)

    # Store secrets encrypted per channel.
    now = datetime.now(UTC)
    for key, raw in secret_values.items():
        await prisma.chatchannelsecret.create(
            data={
                "channelId": channel.id,
                "key": key,
                "encryptedValue": _encrypt(raw),
                "createdAt": now,
                "updatedAt": now,
            }
        )

    # Automatically configure Telegram webhook if tunnel URL is set.
    if kind == "telegram" and settings.TUNNEL_URL and payload.telegramBotToken:
        base = settings.TUNNEL_URL.rstrip("/")
        if not channel.webhookToken:
            raise ChatChannelError("Missing webhook token on Telegram channel.")
        webhook_url = f"{base}/webhooks/telegram/{channel.webhookToken}"
        try:
            bot = Bot(token=payload.telegramBotToken)
            await bot.set_webhook(url=webhook_url)
        except Exception as exc:  # pragma: no cover - network/runtime errors
            raise ChatChannelError(f"Failed to set Telegram webhook: {exc}") from exc

    return channel


async def _get_owned_channel(*, user_id: str, channel_id: str) -> ChatChannel:
    channel = await prisma.chatchannel.find_unique(where={"id": channel_id})
    if channel is None or channel.userId != user_id:
        raise ChatChannelError("Chat channel not found.")
    return channel


async def update_chat_channel(
    *, user_id: str, channel_id: str, payload: ChatChannelUpdateRequest
) -> ChatChannel:
    channel = await _get_owned_channel(user_id=user_id, channel_id=channel_id)

    data: dict[str, Any] = {}
    if payload.displayName is not None:
        data["displayName"] = payload.displayName
    if payload.isEnabled is not None:
        data["isEnabled"] = payload.isEnabled

    # Update secrets if provided.
    secret_updates: dict[str, str] = {}
    if channel.kind == "telegram":
        if payload.telegramBotToken:
            secret_updates["telegramBotToken"] = payload.telegramBotToken
        if payload.telegramChatId:
            secret_updates["telegramChatId"] = payload.telegramChatId
    elif channel.kind == "discord":
        if payload.discordWebhookUrl:
            secret_updates["discordWebhookUrl"] = payload.discordWebhookUrl

    if secret_updates:
        now = datetime.now(UTC)
        for key, raw in secret_updates.items():
            existing = await prisma.chatchannelsecret.find_first(
                where={"channelId": channel.id, "key": key}
            )
            if existing is None:
                await prisma.chatchannelsecret.create(
                    data={
                        "channelId": channel.id,
                        "key": key,
                        "encryptedValue": _encrypt(raw),
                        "createdAt": now,
                        "updatedAt": now,
                    }
                )
            else:
                await prisma.chatchannelsecret.update(
                    where={"id": existing.id},
                    data={
                        "encryptedValue": _encrypt(raw),
                        "updatedAt": now,
                    },
                )

    if data:
        channel = await prisma.chatchannel.update(where={"id": channel.id}, data=data)
    return channel


async def delete_chat_channel(*, user_id: str, channel_id: str) -> None:
    channel = await _get_owned_channel(user_id=user_id, channel_id=channel_id)
    # Delete secrets first to avoid dangling references.
    await prisma.chatchannelsecret.delete_many(where={"channelId": channel.id})
    await prisma.chatchannel.delete(where={"id": channel.id})


async def get_channel_secret_value(
    *, user_id: str, channel_id: str, key: str
) -> str | None:
    """Return decrypted secret value for a specific chat channel key, or None."""
    channel = await _get_owned_channel(user_id=user_id, channel_id=channel_id)
    secret = await prisma.chatchannelsecret.find_first(
        where={"channelId": channel.id, "key": key}
    )
    if secret is None:
        return None
    return _decrypt(secret.encryptedValue)


async def get_telegram_credentials(
    *, user_id: str, channel_id: str
) -> tuple[str, str]:
    """Return (bot_token, chat_id) for a Telegram chat channel."""
    channel = await _get_owned_channel(user_id=user_id, channel_id=channel_id)
    if channel.kind != "telegram":
        raise ChatChannelError("Channel is not a Telegram channel.")
    bot_token = await get_channel_secret_value(
        user_id=user_id, channel_id=channel_id, key="telegramBotToken"
    )
    chat_id = await get_channel_secret_value(
        user_id=user_id, channel_id=channel_id, key="telegramChatId"
    )
    if not bot_token or not chat_id:
        raise ChatChannelError("Telegram channel is missing credentials.")
    return bot_token, chat_id


