from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.schemas.usage_rankings import RankedIdItem, RankedItem, UsageRankingsResponse


prisma = None


def _get_prisma():
    global prisma
    if prisma is not None:
        return prisma

    # Lazy import so unit tests can run without prisma installed.
    from app.db.client import prisma as prisma_client

    prisma = prisma_client
    return prisma


def _safe_str(value: object | None) -> str | None:
    if value is None:
        return None
    try:
        s = str(value)
    except Exception:
        return None
    s = s.strip()
    return s or None


async def _group_by_name(*, user_id: str, kind: str, since: datetime) -> list[RankedItem]:
    prisma_client = _get_prisma()
    grouped = await prisma_client.usageevent.group_by(
        by=["name"],
        where={
            "userId": user_id,
            "kind": kind,
            "createdAt": {"gte": since},
            "status": {"in": ["ok", "error"]},
        },
        count={"_all": True},
    )

    rows: list[RankedItem] = []
    for g in grouped or []:
        name = _safe_str(g.get("name")) or "unknown"
        count = int((g.get("_count") or {}).get("_all") or 0)
        rows.append(RankedItem(name=name, count=count))

    rows.sort(key=lambda r: r.count, reverse=True)
    return rows


async def _group_by_target_id(*, user_id: str, kind: str, since: datetime) -> list[tuple[str, int]]:
    prisma_client = _get_prisma()
    grouped = await prisma_client.usageevent.group_by(
        by=["targetId"],
        where={
            "userId": user_id,
            "kind": kind,
            "createdAt": {"gte": since},
            "status": {"in": ["ok", "error"]},
        },
        count={"_all": True},
    )

    rows: list[tuple[str, int]] = []
    for g in grouped or []:
        tid = _safe_str(g.get("targetId"))
        if not tid:
            continue
        count = int((g.get("_count") or {}).get("_all") or 0)
        rows.append((tid, count))

    rows.sort(key=lambda p: p[1], reverse=True)
    return rows


async def _fetch_id_to_name(*, model: str, ids: list[str]) -> dict[str, str | None]:
    if not ids:
        return {}

    prisma_client = _get_prisma()
    table = getattr(prisma_client, model, None)
    if table is None:
        return {}

    records = await table.find_many(where={"id": {"in": ids}})
    mapping: dict[str, str | None] = {}
    for r in records or []:
        rid = _safe_str(getattr(r, "id", None))
        if not rid:
            continue
        mapping[rid] = _safe_str(getattr(r, "name", None))
    return mapping


async def get_user_rankings(*, user_id: str, days: int, limit: int = 25) -> UsageRankingsResponse:
    days = max(1, min(365, int(days)))
    limit = max(1, min(250, int(limit)))
    since = datetime.now(timezone.utc) - timedelta(days=days)

    tools = (await _group_by_name(user_id=user_id, kind="tool_invocation", since=since))[:limit]
    skills = (await _group_by_name(user_id=user_id, kind="skill_invocation", since=since))[:limit]

    workflow_counts = (
        await _group_by_target_id(user_id=user_id, kind="workflow_run", since=since)
    )[:limit]
    cron_counts = (await _group_by_target_id(user_id=user_id, kind="cron_job_run", since=since))[
        :limit
    ]
    subagent_counts = (await _group_by_target_id(user_id=user_id, kind="delegation", since=since))[
        :limit
    ]

    wf_ids = [wid for wid, _ in workflow_counts]
    cron_ids = [cid for cid, _ in cron_counts]
    agent_ids = [aid for aid, _ in subagent_counts]

    wf_name = await _fetch_id_to_name(model="workflow", ids=wf_ids)
    cron_name = await _fetch_id_to_name(model="cronjob", ids=cron_ids)
    agent_name = await _fetch_id_to_name(model="agent", ids=agent_ids)

    workflows = [
        RankedIdItem(id=wid, name=wf_name.get(wid), count=int(count))
        for wid, count in workflow_counts
        if wid
    ]
    cron_jobs = [
        RankedIdItem(id=cid, name=cron_name.get(cid), count=int(count))
        for cid, count in cron_counts
        if cid
    ]
    subagents = [
        RankedIdItem(id=aid, name=agent_name.get(aid), count=int(count))
        for aid, count in subagent_counts
        if aid
    ]

    return UsageRankingsResponse(
        days=days,
        tools=tools,
        skills=skills,
        workflows=workflows,
        cronJobs=cron_jobs,
        subagents=subagents,
    )
