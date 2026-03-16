from __future__ import annotations

import logging
from datetime import datetime, timezone

from prisma import Json

from app.db.client import prisma
from app.prompts import build_routing_section

logger = logging.getLogger(__name__)

_CACHE_KEY = "mainAgentRoutingCache"


async def rebuild_main_prompt_cache(*, user_id: str) -> datetime:
    """Build the routing section for a user's sub-agents and store it in UserConfig.

    Returns the UTC timestamp of the rebuild.
    """
    sub_agents = await prisma.agent.find_many(
        where={"userId": user_id, "kind": "sub"},
        order={"createdAt": "asc"},
    )
    routing_section = build_routing_section(sub_agents)
    built_at = datetime.now(timezone.utc)

    existing = await prisma.userconfig.find_unique(
        where={"userId_key": {"userId": user_id, "key": _CACHE_KEY}}
    )
    payload = Json(
        {
            "routing": routing_section,
            "agentCount": len(sub_agents),
            "builtAt": built_at.isoformat(),
        }
    )
    if existing is None:
        await prisma.userconfig.create(
            data={"userId": user_id, "key": _CACHE_KEY, "valueJson": payload}
        )
    else:
        await prisma.userconfig.update(
            where={"id": existing.id},
            data={"valueJson": payload},
        )

    logger.info(
        "Rebuilt agent routing cache for user %s (%d sub-agents)", user_id, len(sub_agents)
    )
    return built_at


async def get_cached_routing(*, user_id: str) -> str | None:
    """Return the pre-built routing section, or None if the cache is cold."""
    record = await prisma.userconfig.find_unique(
        where={"userId_key": {"userId": user_id, "key": _CACHE_KEY}}
    )
    if record is None:
        return None
    value = record.valueJson
    if isinstance(value, dict):
        return value.get("routing")
    return None


async def get_cache_info(*, user_id: str) -> dict | None:
    """Return cache metadata (builtAt, agentCount), or None if the cache is cold."""
    record = await prisma.userconfig.find_unique(
        where={"userId_key": {"userId": user_id, "key": _CACHE_KEY}}
    )
    if record is None:
        return None
    value = record.valueJson
    if isinstance(value, dict):
        return {
            "builtAt": value.get("builtAt"),
            "agentCount": value.get("agentCount"),
        }
    return None


async def _needs_rebuild(*, user_id: str) -> bool:
    """Return True if the routing cache is missing or stale relative to the user's agents."""
    info = await get_cache_info(user_id=user_id)
    if info is None:
        return True  # cache is cold

    built_at_str = info.get("builtAt")
    if not built_at_str:
        return True

    # Find the most recently modified sub-agent for this user.
    latest_agent = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub"},
        order={"updatedAt": "desc"},
    )
    if latest_agent is None:
        return False  # no sub-agents — nothing to rebuild

    # Rebuild only if an agent was updated after the cache was last built.
    return latest_agent.updatedAt.isoformat() > built_at_str


async def rebuild_all_prompt_caches() -> None:
    """Nightly sweep — rebuild the routing cache only for users whose agents have
    changed since the last build. Users already up-to-date are skipped entirely."""
    users = await prisma.user.find_many()
    logger.info("Nightly routing cache sweep: checking %d users", len(users))
    rebuilt = 0
    skipped = 0
    failed = 0
    for user in users:
        try:
            if not await _needs_rebuild(user_id=user.id):
                skipped += 1
                continue
            await rebuild_main_prompt_cache(user_id=user.id)
            rebuilt += 1
        except Exception:
            logger.exception("Failed to rebuild routing cache for user %s", user.id)
            failed += 1
    logger.info(
        "Nightly routing cache sweep complete: %d rebuilt, %d skipped (up-to-date), %d failed",
        rebuilt,
        skipped,
        failed,
    )
