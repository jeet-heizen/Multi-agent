from __future__ import annotations
from pydantic import BaseModel

from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from prisma.models import User

from app.api.deps import get_current_user
from app.core.settings import settings
from app.db.client import prisma
from app.schemas.user_usage import (
    CapabilityUsageResponse,
    ChatsCapabilityUsage,
    SkillsCapabilityUsage,
    TokenUsageLogPublicUser,
    XApiTokenUsagePublicUser,
    XApiUsageDetails,
    ProviderModelUsage,
    ProvidersUsageResponse,
    UsageTimeSeriesExtendedPoint,
    UsageTimeSeriesResponse,
    UsageCategoryBreakdown,
    UsageTimeSeriesPoint,
    WorkflowRunUsage,
    WorkflowsCapabilityUsage,
    UserUsageDetails,
    UserUsageSummary,
)
from app.schemas.usage_rankings import UsageRankingsResponse
from app.services.usage_rankings_service import get_user_rankings

router = APIRouter()


def _utc_day_start(*, days: int) -> tuple[datetime, list[str]]:
    now = datetime.now(timezone.utc)
    # Include today as the last point.
    start_day = now.date() - timedelta(days=max(1, days) - 1)
    start_dt = datetime(
        year=start_day.year,
        month=start_day.month,
        day=start_day.day,
        tzinfo=timezone.utc,
    )
    keys = [(start_day + timedelta(days=i)).isoformat() for i in range(max(1, days))]
    return start_dt, keys


def _local_day_start(*, days: int, tz_offset_minutes: int) -> tuple[datetime, list[str]]:
    """Bucket by the user's local date rather than UTC.

    tz_offset_minutes comes from JS Date.getTimezoneOffset(), which returns
    (UTC - local) in minutes — positive for timezones west of UTC (e.g. +420
    for PDT = UTC-7).  Negative for east (e.g. -330 for IST = UTC+5:30).
    """
    now_utc = datetime.now(timezone.utc)
    # Shift to local "now" by subtracting the offset.
    now_local = now_utc + timedelta(minutes=-tz_offset_minutes)
    today_local = now_local.date()
    start_local = today_local - timedelta(days=max(1, days) - 1)

    # UTC equivalent of local midnight at start_local:
    # local midnight + offset_minutes = UTC
    since_utc = datetime(
        year=start_local.year,
        month=start_local.month,
        day=start_local.day,
        tzinfo=timezone.utc,
    ) + timedelta(minutes=tz_offset_minutes)

    keys = [(start_local + timedelta(days=i)).isoformat() for i in range(max(1, days))]
    return since_utc, keys


def _where_for_user(
    *,
    user_id: str,
    since: datetime,
    category: str | None,
    conversation_id: str | None,
    agent_id: str | None,
) -> dict[str, object]:
    where: dict[str, object] = {
        "userId": user_id,
        "createdAt": {"gte": since},
    }
    if category:
        # Stored as `reason` in DB.
        where["reason"] = category
    if conversation_id:
        where["conversationId"] = conversation_id
    if agent_id:
        where["agentId"] = agent_id
    return where


def _pricing_for(provider: str, model: str) -> tuple[float, float]:
    provider_pricing = settings.MODEL_PRICING.get(provider, {})
    return provider_pricing.get(model, settings.DEFAULT_MODEL_PRICING)


def _cost_parts_cents(
    *, provider: str, model: str, input_tokens: int, output_tokens: int
) -> tuple[float, float, float]:
    usd_in_per_1m, usd_out_per_1m = _pricing_for(provider, model)

    # Pricing is USD per 1M tokens; API returns cost in cents.
    in_cost_cents = (input_tokens / 1_000_000.0) * usd_in_per_1m * 100.0
    out_cost_cents = (output_tokens / 1_000_000.0) * usd_out_per_1m * 100.0
    total_cents = in_cost_cents + out_cost_cents
    return round(in_cost_cents, 4), round(out_cost_cents, 4), round(total_cents, 4)


@router.get("", response_model=UserUsageSummary)
async def get_usage_summary(
    days: int = 30,
    category: str | None = None,
    conversation_id: str | None = None,
    agent_id: str | None = None,
    current_user: User = Depends(get_current_user),
) -> UserUsageSummary:
    days = max(1, min(365, int(days)))
    since, day_keys = _utc_day_start(days=days)

    where = _where_for_user(
        user_id=current_user.id,
        since=since,
        category=category,
        conversation_id=conversation_id,
        agent_id=agent_id,
    )

    # Category breakdown (cost-sliced in UI, but keep tokens + count too).
    grouped = await prisma.tokenusagelog.group_by(
        by=["reason"],
        where=where,
        sum={
            "inputTokens": True,
            "outputTokens": True,
            "totalTokens": True,
            "costCents": True,
        },
        count={"_all": True},
    )

    by_cat: list[UsageCategoryBreakdown] = []
    total_in = 0
    total_out = 0
    total_tokens = 0
    total_cost = 0.0

    for g in grouped:
        cat = g.get("reason") or "unknown"
        sums = g.get("_sum", {})
        counts = g.get("_count", {})

        i = int(sums.get("inputTokens") or 0)
        o = int(sums.get("outputTokens") or 0)
        t = int(sums.get("totalTokens") or 0)
        c = float(sums.get("costCents") or 0.0)
        n = int(counts.get("_all") or 0)

        total_in += i
        total_out += o
        total_tokens += t
        total_cost += c

        by_cat.append(
            UsageCategoryBreakdown(
                category=str(cat),
                inputTokens=i,
                outputTokens=o,
                totalTokens=t,
                costCents=round(c, 4),
                count=n,
            )
        )

    by_cat.sort(key=lambda r: r.costCents, reverse=True)

    # Daily time series.
    # We pull all logs in the window and aggregate by UTC day.
    logs = await prisma.tokenusagelog.find_many(
        where=where,
        order={"createdAt": "asc"},
        take=20000,
    )

    acc = defaultdict(lambda: {"in": 0, "out": 0, "t": 0, "c": 0.0})
    for l in logs:
        dt = getattr(l, "createdAt", None)
        if dt is None:
            continue
        day = dt.astimezone(timezone.utc).date().isoformat()
        row = acc[day]
        row["in"] += int(getattr(l, "inputTokens", 0) or 0)
        row["out"] += int(getattr(l, "outputTokens", 0) or 0)
        row["t"] += int(getattr(l, "totalTokens", 0) or 0)
        row["c"] += float(getattr(l, "costCents", 0.0) or 0.0)

    series: list[UsageTimeSeriesPoint] = []
    for day in day_keys:
        row = acc.get(day)
        if not row:
            series.append(
                UsageTimeSeriesPoint(
                    date=day,
                    inputTokens=0,
                    outputTokens=0,
                    totalTokens=0,
                    costCents=0.0,
                )
            )
        else:
            series.append(
                UsageTimeSeriesPoint(
                    date=day,
                    inputTokens=int(row["in"]),
                    outputTokens=int(row["out"]),
                    totalTokens=int(row["t"]),
                    costCents=round(float(row["c"]), 4),
                )
            )

    return UserUsageSummary(
        days=days,
        category=category,
        conversationId=conversation_id,
        agentId=agent_id,
        totalInputTokens=total_in,
        totalOutputTokens=total_out,
        totalTokens=total_tokens,
        totalCostCents=round(total_cost, 4),
        byCategory=by_cat,
        timeSeries=series,
    )


@router.get("/details", response_model=UserUsageDetails)
async def get_usage_details(
    days: int = 30,
    category: str | None = None,
    conversation_id: str | None = None,
    agent_id: str | None = None,
    limit: int = 100,
    offset: int = 0,
    current_user: User = Depends(get_current_user),
) -> UserUsageDetails:
    days = max(1, min(365, int(days)))
    since, _ = _utc_day_start(days=days)
    where = _where_for_user(
        user_id=current_user.id,
        since=since,
        category=category,
        conversation_id=conversation_id,
        agent_id=agent_id,
    )

    take = max(1, min(500, int(limit)))
    skip = max(0, int(offset))

    total = await prisma.tokenusagelog.count(where=where)
    logs = await prisma.tokenusagelog.find_many(
        where=where,
        order={"createdAt": "desc"},
        take=take,
        skip=skip,
    )

    public = [
        TokenUsageLogPublicUser(
            id=l.id,
            category=str(getattr(l, "reason", None) or "unknown"),
            provider=l.provider,
            model=l.model,
            inputTokens=int(getattr(l, "inputTokens", 0) or 0),
            outputTokens=int(getattr(l, "outputTokens", 0) or 0),
            totalTokens=int(getattr(l, "totalTokens", 0) or 0),
            costCents=float(getattr(l, "costCents", 0.0) or 0.0),
            serviceCostCents=float(getattr(l, "serviceCostCents", 0.0) or 0.0),
            createdAt=l.createdAt,
            conversationId=getattr(l, "conversationId", None),
            agentId=getattr(l, "agentId", None),
        )
        for l in logs
    ]

    return UserUsageDetails(totalCount=int(total), logs=public)


@router.get("/x-api/details", response_model=XApiUsageDetails)
async def get_x_api_usage_details(
    days: int = 30,
    limit: int = 100,
    offset: int = 0,
    current_user: User = Depends(get_current_user),
) -> XApiUsageDetails:
    days = max(1, min(365, int(days)))
    since, _ = _utc_day_start(days=days)

    take = max(1, min(500, int(limit)))
    skip = max(0, int(offset))

    where = {
        "userId": current_user.id,
        "createdAt": {"gte": since},
    }

    total = await prisma.xapitokenusage.count(where=where)
    logs = await prisma.xapitokenusage.find_many(
        where=where,
        order={"createdAt": "desc"},
        take=take,
        skip=skip,
    )

    public = [
        XApiTokenUsagePublicUser(
            id=l.id,
            operation=str(getattr(l, "operation", None) or "unknown"),
            costDollars=float(getattr(l, "costDollars", 0.0) or 0.0),
            marginDollars=float(getattr(l, "marginDollars", 0.0) or 0.0),
            createdAt=l.createdAt,
            conversationId=getattr(l, "conversationId", None),
            agentId=getattr(l, "agentId", None),
            meta=getattr(l, "meta", None),
        )
        for l in logs
    ]

    return XApiUsageDetails(totalCount=int(total), logs=public)


@router.get("/providers", response_model=ProvidersUsageResponse)
async def get_usage_providers(
    days: int = 30,
    category: str | None = None,
    current_user: User = Depends(get_current_user),
) -> ProvidersUsageResponse:
    """Provider/model breakdown for the current user.

    Includes request distribution (% of total records).
    """
    days = max(1, min(365, int(days)))
    since, _ = _utc_day_start(days=days)

    where = _where_for_user(
        user_id=current_user.id,
        since=since,
        category=category,
        conversation_id=None,
        agent_id=None,
    )

    grouped = await prisma.tokenusagelog.group_by(
        by=["provider", "model"],
        where=where,
        sum={
            "inputTokens": True,
            "outputTokens": True,
            "totalTokens": True,
            "costCents": True,
        },
        count={"_all": True},
    )

    total_requests = sum(int(g.get("_count", {}).get("_all") or 0) for g in grouped) or 0

    rows: list[ProviderModelUsage] = []
    for g in grouped:
        provider = str(g.get("provider") or "unknown")
        model = str(g.get("model") or "unknown")
        sums = g.get("_sum", {})
        counts = g.get("_count", {})

        i = int(sums.get("inputTokens") or 0)
        o = int(sums.get("outputTokens") or 0)
        t = int(sums.get("totalTokens") or 0)
        req = int(counts.get("_all") or 0)

        in_cost, out_cost, total_cost = _cost_parts_cents(
            provider=provider,
            model=model,
            input_tokens=i,
            output_tokens=o,
        )

        share = (req / total_requests) if total_requests else 0.0
        rows.append(
            ProviderModelUsage(
                provider=provider,
                model=model,
                inputTokens=i,
                outputTokens=o,
                totalTokens=t,
                inputCostCents=in_cost,
                outputCostCents=out_cost,
                totalCostCents=total_cost,
                requestCount=req,
                requestShare=round(float(share), 6),
            )
        )

    rows.sort(key=lambda r: r.totalCostCents, reverse=True)
    return ProvidersUsageResponse(days=days, category=category, rows=rows)


@router.get("/time-series", response_model=UsageTimeSeriesResponse)
async def get_usage_time_series(
    days: int = 30,
    category: str | None = None,
    tz_offset: int = 0,
    current_user: User = Depends(get_current_user),
) -> UsageTimeSeriesResponse:
    """Time series for charts, bucketed by the user's local date.

    tz_offset: value of JS Date.getTimezoneOffset() — (UTC - local) in minutes.
    e.g. +420 for PDT (UTC-7), -330 for IST (UTC+5:30).  Defaults to 0 (UTC).
    """
    days = max(1, min(365, int(days)))
    tz_offset = max(-840, min(840, int(tz_offset)))
    since, day_keys = _local_day_start(days=days, tz_offset_minutes=tz_offset)

    where = _where_for_user(
        user_id=current_user.id,
        since=since,
        category=category,
        conversation_id=None,
        agent_id=None,
    )

    logs = await prisma.tokenusagelog.find_many(
        where=where,
        order={"createdAt": "asc"},
        take=20000,
    )

    acc = defaultdict(
        lambda: {
            "in": 0,
            "out": 0,
            "t": 0,
            "in_cost": 0.0,
            "out_cost": 0.0,
            "total_cost": 0.0,
            "cron_cost": 0.0,
            "chat": 0,
            "workflow": 0,
            "cron": 0,
        }
    )

    tz_delta = timedelta(minutes=-tz_offset)
    for l in logs:
        dt = getattr(l, "createdAt", None)
        if dt is None:
            continue
        # Convert to user's local date for bucketing
        local_dt = dt.astimezone(timezone.utc) + tz_delta
        day = local_dt.date().isoformat()
        row = acc[day]

        i = int(getattr(l, "inputTokens", 0) or 0)
        o = int(getattr(l, "outputTokens", 0) or 0)
        t = int(getattr(l, "totalTokens", 0) or 0)
        row["in"] += i
        row["out"] += o
        row["t"] += t

        provider = str(getattr(l, "provider", None) or "unknown")
        model = str(getattr(l, "model", None) or "unknown")
        in_cost, out_cost, total_cost = _cost_parts_cents(
            provider=provider,
            model=model,
            input_tokens=i,
            output_tokens=o,
        )
        row["in_cost"] += in_cost
        row["out_cost"] += out_cost
        row["total_cost"] += total_cost

        cat = str(getattr(l, "reason", None) or "unknown")
        if cat == "chat":
            row["chat"] += 1
        elif cat == "workflow":
            row["workflow"] += 1
        elif cat == "cron":
            row["cron"] += 1
            row["cron_cost"] += total_cost

    points: list[UsageTimeSeriesExtendedPoint] = []
    for day in day_keys:
        row = acc.get(day)
        if not row:
            points.append(
                UsageTimeSeriesExtendedPoint(
                    date=day,
                    inputTokens=0,
                    outputTokens=0,
                    totalTokens=0,
                    inputCostCents=0.0,
                    outputCostCents=0.0,
                    totalCostCents=0.0,
                    chatCount=0,
                    workflowCount=0,
                    cronCount=0,
                )
            )
        else:
            cron_cost = round(float(row["cron_cost"]), 4)
            total_cost_day = round(float(row["total_cost"]), 4)
            points.append(
                UsageTimeSeriesExtendedPoint(
                    date=day,
                    inputTokens=int(row["in"]),
                    outputTokens=int(row["out"]),
                    totalTokens=int(row["t"]),
                    inputCostCents=round(float(row["in_cost"]), 4),
                    outputCostCents=round(float(row["out_cost"]), 4),
                    totalCostCents=total_cost_day,
                    chatCount=int(row["chat"]),
                    workflowCount=int(row["workflow"]),
                    cronCount=int(row["cron"]),
                    cronCostCents=cron_cost,
                    onDemandCostCents=round(max(0.0, total_cost_day - cron_cost), 4),
                )
            )

    return UsageTimeSeriesResponse(days=days, category=category, points=points)


@router.get("/capabilities", response_model=CapabilityUsageResponse)
async def get_usage_capabilities(
    days: int = 30,
    current_user: User = Depends(get_current_user),
) -> CapabilityUsageResponse:
    """Capability usage dashboard data.

    NOTE: Some sections are partial until TokenUsageLog includes more attribution fields.
    """
    days = max(1, min(365, int(days)))
    since, _ = _utc_day_start(days=days)

    # Chats: conversation-wise breakdown of cost for chat category.
    chat_where = _where_for_user(
        user_id=current_user.id,
        since=since,
        category="chat",
        conversation_id=None,
        agent_id=None,
    )

    conv_groups = await prisma.tokenusagelog.group_by(
        by=["conversationId"],
        where={**chat_where, "conversationId": {"not": None}},
        sum={"totalTokens": True, "costCents": True},
        count={"_all": True},
        min={"createdAt": True},
        max={"createdAt": True},
    )

    conv_ids = [g.get("conversationId") for g in conv_groups if g.get("conversationId")]
    conversations = (
        await prisma.conversation.find_many(
            where={"id": {"in": conv_ids}, "userId": current_user.id}
        )
        if conv_ids
        else []
    )
    conv_meta = {c.id: c for c in conversations}

    chat_conversations = []
    for g in conv_groups:
        cid = g.get("conversationId")
        if not cid:
            continue
        sums = g.get("_sum", {})
        counts = g.get("_count", {})
        mins = g.get("_min", {})
        maxs = g.get("_max", {})
        c = conv_meta.get(cid)
        chat_conversations.append(
            {
                "conversationId": cid,
                "title": getattr(c, "title", None) if c else None,
                "channel": getattr(c, "channel", None) if c else None,
                "totalTokens": int(sums.get("totalTokens") or 0),
                "totalCostCents": round(float(sums.get("costCents") or 0.0), 4),
                "requestCount": int(counts.get("_all") or 0),
                "firstAt": mins.get("createdAt"),
                "lastAt": maxs.get("createdAt"),
            }
        )
    chat_conversations.sort(key=lambda r: r["totalCostCents"], reverse=True)

    # Workflows: run counts (from WorkflowRun). Token usage attribution per workflow is TODO.
    workflows = await prisma.workflow.find_many(where={"userId": current_user.id})
    wf_ids = [w.id for w in workflows]
    wf_name = {w.id: w.name for w in workflows}

    wf_runs = (
        await prisma.workflowrun.find_many(
            where={"workflowId": {"in": wf_ids}, "startedAt": {"gte": since}},
            order={"startedAt": "desc"},
            take=20000,
        )
        if wf_ids
        else []
    )
    wf_counts: dict[str, int] = defaultdict(int)
    for r in wf_runs:
        wf_counts[getattr(r, "workflowId", "")] += 1
    wf_rows = [
        WorkflowRunUsage(workflowId=wid, name=wf_name.get(wid, wid), runCount=count)
        for wid, count in wf_counts.items()
        if wid
    ]
    wf_rows.sort(key=lambda r: r.runCount, reverse=True)

    # Skills: stub.
    # TODO plan:
    # - Add fields to TokenUsageLog: toolName/skillName/invocationId; record them during tool execution.
    # - Then aggregate in this endpoint by skillName.

    return CapabilityUsageResponse(
        days=days,
        chats=ChatsCapabilityUsage(
            totalChats=len(chat_conversations), conversations=chat_conversations
        ),
        workflows=WorkflowsCapabilityUsage(totalWorkflowRuns=len(wf_runs), workflows=wf_rows),
        skills=SkillsCapabilityUsage(rows=[]),
    )


@router.get("/rankings", response_model=UsageRankingsResponse)
async def get_usage_rankings(
    days: int = 30,
    current_user: User = Depends(get_current_user),
) -> UsageRankingsResponse:
    days = max(1, min(365, int(days)))
    return await get_user_rankings(user_id=current_user.id, days=days)


# --- X API Usage ---


class XApiUsagePoint(BaseModel):
    date: str
    costDollars: float
    marginDollars: float
    count: int


class XApiTimeSeriesResponse(BaseModel):
    days: int
    points: list[XApiUsagePoint]


class XApiSummaryResponse(BaseModel):
    days: int
    totalCostDollars: float
    totalMarginDollars: float
    totalCalls: int


@router.get("/x-api-time-series", response_model=XApiTimeSeriesResponse)
async def get_x_api_usage_time_series(
    days: int = 90,
    current_user: User = Depends(get_current_user),
):
    from fastapi import HTTPException
    from app.services.usage_service import get_x_api_usage_time_series

    try:
        points = await get_x_api_usage_time_series(current_user.id, days)
        return {"days": days, "points": points}
    except Exception as e:
        raise HTTPException(status_code=500, detail="Failed to fetch X API usage")


@router.get("/x-api-summary", response_model=XApiSummaryResponse)
async def get_x_api_usage_summary(
    days: int = 30,
    current_user: User = Depends(get_current_user),
):
    from fastapi import HTTPException
    from app.services.usage_service import get_x_api_usage_summary

    try:
        summary = await get_x_api_usage_summary(current_user.id, days)
        return {"days": days, **summary}
    except Exception as e:
        raise HTTPException(status_code=500, detail="Failed to fetch X API summary")
