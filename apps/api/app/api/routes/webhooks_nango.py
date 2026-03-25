from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Request

from app.core.settings import settings
from app.services.nango_connection_service import upsert_connection

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/ping")
async def nango_ping() -> dict[str, str]:
    """Health check endpoint — Nango can use this to verify the webhook URL is reachable."""
    return {"status": "ok"}


@router.post("")
async def nango_webhook(request: Request) -> dict[str, object]:
    payload: Any = await request.json()
    logger.info("Nango webhook received: %s", payload)

    if not isinstance(payload, dict):
        return {"ok": True}

    if payload.get("type") != "auth":
        return {"ok": True}

    if payload.get("success") is not True:
        return {"ok": True}

    operation = payload.get("operation")
    if operation not in ("creation", "override"):
        return {"ok": True}

    provider_config_key = payload.get("providerConfigKey")
    connection_id = payload.get("connectionId")
    tags = payload.get("tags")
    end_user_id = tags.get("end_user_id") if isinstance(tags, dict) else None

    logger.info(
        "Nango auth event: operation=%s, provider=%s, connectionId=%s, userId=%s",
        operation,
        provider_config_key,
        connection_id,
        end_user_id,
    )

    if not isinstance(end_user_id, str) or not isinstance(connection_id, str):
        logger.warning("Nango webhook: missing end_user_id or connection_id")
        return {"ok": True}

    await upsert_connection(
        user_id=end_user_id,
        integration_id=provider_config_key,
        connection_id=connection_id,
    )
    logger.info(
        "Stored Nango connection for user=%s, integration=%s", end_user_id, provider_config_key
    )

    return {"ok": True}
