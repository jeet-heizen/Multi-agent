from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from prisma import Json
from prisma.models import User
from pydantic import BaseModel

from app.api.deps import get_current_user
from app.db.client import prisma

router = APIRouter()

_FAV_AGENT_KEY = "favoriteAgentIds"
_FAV_WORKFLOW_KEY = "favoriteWorkflowIds"
_FAV_PAGE_KEY = "favoritePageIds"

RECENCY_DAYS = 7
SUGGESTION_TOTAL = 9
RESERVED_PER_TYPE = 2  # guarantee at least this many of each type when available


class MentionSuggestion(BaseModel):
    type: str  # "page" | "workflow" | "agent"
    id: str
    name: str
    pinned: bool = False
    recent: bool = False


class FavoritesPayload(BaseModel):
    ids: list[str]


# ── Shared helpers ────────────────────────────────────────────────────────────

async def _get_favorites(user_id: str, key: str) -> list[str]:
    record = await prisma.userconfig.find_unique(
        where={"userId_key": {"userId": user_id, "key": key}}
    )
    if record is None:
        return []
    value = record.valueJson
    if isinstance(value, list):
        return [str(v) for v in value]
    return []


async def _put_favorites(user_id: str, key: str, ids: list[str]) -> list[str]:
    existing = await prisma.userconfig.find_unique(
        where={"userId_key": {"userId": user_id, "key": key}}
    )
    if existing is None:
        await prisma.userconfig.create(
            data={"userId": user_id, "key": key, "valueJson": Json(ids)}
        )
    else:
        await prisma.userconfig.update(
            where={"id": existing.id},
            data={"valueJson": Json(ids)},
        )
    return ids


def _build_priority_list(
    all_items: list[dict],
    pinned_ids_ordered: list[str],
    recent_ids_ordered: list[str],
    item_type: str,
) -> list[MentionSuggestion]:
    """
    Returns items ordered by:
      1. Pinned (in the user's saved pin order)
      2. Recently used (most-recent-first, from UsageEvent)
      3. Everything else (in the API's default order)
    """
    pinned_set = set(pinned_ids_ordered)
    by_id = {item["id"]: item["name"] for item in all_items}
    seen: set[str] = set()
    result: list[MentionSuggestion] = []

    for pid in pinned_ids_ordered:
        if pid in by_id and pid not in seen:
            seen.add(pid)
            result.append(MentionSuggestion(type=item_type, id=pid, name=by_id[pid], pinned=True, recent=False))

    for rid in recent_ids_ordered:
        if rid in by_id and rid not in seen:
            seen.add(rid)
            result.append(MentionSuggestion(type=item_type, id=rid, name=by_id[rid], pinned=False, recent=True))

    for item in all_items:
        if item["id"] not in seen:
            seen.add(item["id"])
            result.append(MentionSuggestion(type=item_type, id=item["id"], name=item["name"], pinned=False, recent=False))

    return result


def _dedup_event_ids(events: list, id_field: str = "targetId") -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for ev in events:
        tid = getattr(ev, id_field, None)
        if tid and tid not in seen:
            seen.add(tid)
            result.append(tid)
    return result


# ── Favorites endpoints ───────────────────────────────────────────────────────

@router.get("/pages/favorites", response_model=list[str])
async def get_page_favorites(current_user: User = Depends(get_current_user)) -> list[str]:
    return await _get_favorites(current_user.id, _FAV_PAGE_KEY)


@router.put("/pages/favorites", response_model=list[str])
async def put_page_favorites(
    payload: FavoritesPayload,
    current_user: User = Depends(get_current_user),
) -> list[str]:
    return await _put_favorites(current_user.id, _FAV_PAGE_KEY, payload.ids)


@router.get("/workflows/favorites", response_model=list[str])
async def get_workflow_favorites(current_user: User = Depends(get_current_user)) -> list[str]:
    return await _get_favorites(current_user.id, _FAV_WORKFLOW_KEY)


@router.put("/workflows/favorites", response_model=list[str])
async def put_workflow_favorites(
    payload: FavoritesPayload,
    current_user: User = Depends(get_current_user),
) -> list[str]:
    return await _put_favorites(current_user.id, _FAV_WORKFLOW_KEY, payload.ids)


@router.get("/agents/favorites", response_model=list[str])
async def get_agent_favorites(current_user: User = Depends(get_current_user)) -> list[str]:
    return await _get_favorites(current_user.id, _FAV_AGENT_KEY)


@router.put("/agents/favorites", response_model=list[str])
async def put_agent_favorites(
    payload: FavoritesPayload,
    current_user: User = Depends(get_current_user),
) -> list[str]:
    return await _put_favorites(current_user.id, _FAV_AGENT_KEY, payload.ids)


# ── Suggestions endpoint ──────────────────────────────────────────────────────

@router.get("/suggestions", response_model=list[MentionSuggestion])
async def get_mention_suggestions(
    current_user: User = Depends(get_current_user),
) -> list[MentionSuggestion]:
    """
    Returns up to 9 prioritised mention suggestions for the @ menu.

    Ordering within each type:
      1. Pinned/favourited items (in saved pin order)
      2. Recently used in the last 7 days (most-recent-first from UsageEvent)
      3. Everything else (default API order)

    Diversity guarantee: at least RESERVED_PER_TYPE items from each type are
    included whenever the user has that many items. Remaining slots are filled
    round-robin from the leftovers of each type.
    """
    user_id = current_user.id
    cutoff = datetime.now(UTC) - timedelta(days=RECENCY_DAYS)

    # Parallel fetch: favorites + recent usage events + all entities
    (
        fav_agent_ids,
        fav_workflow_ids,
        fav_page_ids,
        recent_wf_events,
        recent_agent_events,
        recent_page_events,
        all_pages_raw,
        all_workflows_raw,
        all_agents_raw,
    ) = await asyncio.gather(
        _get_favorites(user_id, _FAV_AGENT_KEY),
        _get_favorites(user_id, _FAV_WORKFLOW_KEY),
        _get_favorites(user_id, _FAV_PAGE_KEY),
        prisma.usageevent.find_many(
            where={"userId": user_id, "kind": "workflow_run", "createdAt": {"gte": cutoff}},
            order={"createdAt": "desc"},
            take=50,
        ),
        prisma.usageevent.find_many(
            where={"userId": user_id, "kind": "delegation", "targetType": "agent", "createdAt": {"gte": cutoff}},
            order={"createdAt": "desc"},
            take=50,
        ),
        prisma.usageevent.find_many(
            where={"userId": user_id, "kind": "mention", "targetType": "page", "createdAt": {"gte": cutoff}},
            order={"createdAt": "desc"},
            take=50,
        ),
        prisma.page.find_many(where={"userId": user_id}, order={"updatedAt": "desc"}),
        prisma.workflow.find_many(where={"userId": user_id}, order={"updatedAt": "desc"}),
        prisma.agent.find_many(where={"userId": user_id, "kind": "sub"}, order={"createdAt": "asc"}),
    )

    recent_workflow_ids = _dedup_event_ids(recent_wf_events)
    recent_agent_ids = _dedup_event_ids(recent_agent_events)
    recent_page_ids = _dedup_event_ids(recent_page_events)

    all_pages = [{"id": p.id, "name": p.title} for p in all_pages_raw]
    all_workflows = [{"id": w.id, "name": w.name} for w in all_workflows_raw]
    all_agents = [{"id": a.id, "name": a.name} for a in all_agents_raw]

    page_priority = _build_priority_list(all_pages, fav_page_ids, recent_page_ids, "page")
    wf_priority = _build_priority_list(all_workflows, fav_workflow_ids, recent_workflow_ids, "workflow")
    agent_priority = _build_priority_list(all_agents, fav_agent_ids, recent_agent_ids, "agent")

    # Reserve RESERVED_PER_TYPE slots from each type
    page_reserved = page_priority[:RESERVED_PER_TYPE]
    wf_reserved = wf_priority[:RESERVED_PER_TYPE]
    agent_reserved = agent_priority[:RESERVED_PER_TYPE]

    reserved = page_reserved + wf_reserved + agent_reserved
    reserved_ids = {item.id for item in reserved}

    # Leftovers after reserved slots are taken
    leftover_pools = [
        [i for i in page_priority if i.id not in reserved_ids],
        [i for i in wf_priority if i.id not in reserved_ids],
        [i for i in agent_priority if i.id not in reserved_ids],
    ]

    # Fill remaining slots round-robin across pool types to keep diversity
    fill: list[MentionSuggestion] = []
    pool_ptrs = [0, 0, 0]
    remaining = SUGGESTION_TOTAL - len(reserved)
    added = 0
    while added < remaining:
        made_progress = False
        for pi, pool in enumerate(leftover_pools):
            if pool_ptrs[pi] < len(pool) and added < remaining:
                fill.append(pool[pool_ptrs[pi]])
                pool_ptrs[pi] += 1
                added += 1
                made_progress = True
        if not made_progress:
            break

    return reserved + fill
