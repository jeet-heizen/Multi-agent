"""Service for AI-generated HTML pages (dashboards, websites, kanban boards)."""

from __future__ import annotations

import json
import logging
from typing import AsyncIterator

from langchain_core.messages import HumanMessage, SystemMessage

from app.db.client import prisma
from app.llm.langgraph.model import build_chat_model
from app.schemas.pages import PageDetailPublic, PagePublic

logger = logging.getLogger(__name__)


class PageError(Exception):
    pass


async def generate_page_clarifications(*, user_id: str, description: str) -> list[dict]:
    """Use an LLM to generate targeted clarifying MCQ questions for a page/dashboard request."""
    from app.llm.langgraph.model import resolve_provider_model
    from app.llm.langgraph.usage_tracker import RunUsageTracker
    from app.services.usage_service import log_usage
    from langchain_core.messages import HumanMessage, SystemMessage

    system_prompt = """You are a design assistant helping a user build an AI-generated HTML dashboard or page.
Given the user's request, generate 2-3 targeted clarifying questions in multiple-choice format.
Only ask about things genuinely unclear or with meaningful alternatives.

Return ONLY valid JSON with no markdown fences:
{"questions": [{"text": "question text", "options": ["Option A", "Option B", "Other"]}]}

Rules:
1. Generate 2-3 questions maximum.
2. Each question must have 3-5 concrete, specific options relevant to the request.
3. The last option of every question MUST always be "Other".
4. Focus on: visual style/layout, data to display, color scheme, specific sections or charts needed."""

    user_msg = f"User's page request: {description}"

    usage = RunUsageTracker()
    provider, model_name = resolve_provider_model(config=None)
    model = build_chat_model(
        streaming=False,
        callbacks=[usage.handler(provider=provider, model=model_name)],
    )
    response = await model.ainvoke(
        [SystemMessage(content=system_prompt), HumanMessage(content=user_msg)]
    )

    try:
        try:
            for totals in usage.grouped().values():
                await log_usage(
                    user_id=user_id,
                    provider=totals.provider,
                    model=totals.model,
                    input_tokens=totals.input_tokens,
                    output_tokens=totals.output_tokens,
                    conversation_id=None,
                    agent_id=None,
                    reason="page",
                )
        except Exception:
            logger.exception("Failed to log token usage for page generation")
    except Exception:
        logger.exception("Failed to log token usage for page clarification")
    raw = response.content if hasattr(response, "content") else str(response)

    raw = raw.strip()
    for fence in ("```json", "```"):
        if raw.startswith(fence):
            raw = raw[len(fence) :]
    if raw.endswith("```"):
        raw = raw[:-3]
    raw = raw.strip()

    try:
        parsed = json.loads(raw)
        questions = parsed.get("questions", [])
        result = []
        for q in questions:
            if (
                isinstance(q, dict)
                and "text" in q
                and "options" in q
                and isinstance(q["options"], list)
            ):
                opts = [o for o in q["options"] if o != "Other"]
                opts.append("Other")
                result.append({"text": q["text"], "options": opts})
        return result if result else _page_fallback_questions()
    except (json.JSONDecodeError, KeyError):
        return _page_fallback_questions()


def _page_fallback_questions() -> list[dict]:
    return [
        {
            "text": "What style should the page have?",
            "options": [
                "Dark / glassmorphism",
                "Light / clean minimal",
                "Colorful / vibrant",
                "Other",
            ],
        },
        {
            "text": "What should the page primarily display?",
            "options": [
                "Charts & analytics",
                "Cards & lists",
                "Kanban board",
                "Table / data grid",
                "Other",
            ],
        },
    ]


def _strip_code_fences(text: str) -> str:
    """Remove ```html ... ``` or ``` ... ``` wrappers that models sometimes add."""
    text = text.strip()
    for prefix in ("```html", "```HTML", "```"):
        if text.startswith(prefix):
            text = text[len(prefix) :]
            break
    if text.endswith("```"):
        text = text[:-3]
    return text.strip()


async def _fetch_user_context(user_id: str) -> dict:
    """Gather platform data to give the AI full context about the user's workspace."""
    import asyncio as _asyncio

    # Run independent DB queries in parallel for speed
    (
        agents,
        workflows,
        skill_installs,
        conversations,
        todos,
        notes,
        google_token,
        usage_logs,
    ) = await _asyncio.gather(
        prisma.agent.find_many(
            where={"userId": user_id},
            order={"createdAt": "asc"},
        ),
        prisma.workflow.find_many(
            where={"userId": user_id},
            order={"updatedAt": "desc"},
            take=20,
        ),
        prisma.skillinstall.find_many(where={"userId": user_id}),
        prisma.conversation.find_many(
            where={"userId": user_id},
            order={"updatedAt": "desc"},
            take=10,
        ),
        prisma.todo.find_many(
            where={"userId": user_id},
            order={"createdAt": "desc"},
            take=20,
        ),
        prisma.note.find_many(
            where={"userId": user_id},
            order={"createdAt": "desc"},
            take=10,
        ),
        prisma.googleoauthtoken.find_unique(where={"userId": user_id}),
        prisma.tokenusagelog.find_many(
            where={"userId": user_id},
            order={"createdAt": "desc"},
            take=500,
        ),
    )

    workflow_ids = [wf.id for wf in workflows]
    recent_runs: list = []
    if workflow_ids:
        recent_runs = await prisma.workflowrun.find_many(
            where={"workflowId": {"in": workflow_ids}},
            order={"startedAt": "desc"},
            take=10,
        )

    def _safe_output(raw) -> dict | None:
        if raw is None:
            return None
        if isinstance(raw, dict):
            return raw
        try:
            return json.loads(str(raw))
        except Exception:
            return {"raw": str(raw)[:500]}

    # Compute usage summary
    total_tokens = sum(int(getattr(l, "totalTokens", 0) or 0) for l in usage_logs)
    total_cost_cents = sum(float(getattr(l, "costCents", 0.0) or 0.0) for l in usage_logs)

    # Connector status
    google_connected = google_token is not None
    connectors = {
        "google": {
            "connected": google_connected,
            "email": google_token.googleEmail if google_connected and google_token else None,
            "services": ["gmail", "google_calendar"] if google_connected else [],
        }
    }

    return {
        "agents": [
            {"id": a.id, "name": a.name, "kind": a.kind, "description": a.description}
            for a in agents
        ],
        "workflows": [
            {
                "id": wf.id,
                "name": wf.name,
                "enabled": wf.enabled,
                "triggerType": wf.triggerType,
            }
            for wf in workflows
        ],
        "skills": [s.name for s in skill_installs],
        "recentWorkflowRuns": [
            {
                "workflowId": r.workflowId,
                "status": r.status,
                "startedAt": str(r.startedAt),
                "output": _safe_output(r.output),
            }
            for r in recent_runs
        ],
        "conversations": [
            {
                "id": c.id,
                "title": c.title,
                "channel": getattr(c, "channel", "web") or "web",
                "updatedAt": str(c.updatedAt),
            }
            for c in conversations
        ],
        "todos": [
            {
                "id": t.id,
                "title": t.title,
                "completed": t.completed,
                "priority": getattr(t, "priority", None),
                "dueDate": str(t.dueDate) if getattr(t, "dueDate", None) else None,
            }
            for t in todos
        ],
        "notes": [
            {"id": n.id, "title": n.title}
            for n in notes
        ],
        "connectors": connectors,
        "usageSummary": {
            "totalTokens": total_tokens,
            "totalCostCents": round(total_cost_cents, 2),
            "logCount": len(usage_logs),
        },
    }


def _build_system_prompt(ctx: dict) -> str:
    ctx_json = json.dumps(ctx, indent=2, default=str)
    google_connected = ctx.get("connectors", {}).get("google", {}).get("connected", False)
    google_note = (
        "Google account IS connected — Gmail and Google Calendar API endpoints are available."
        if google_connected
        else "Google account is NOT connected — skip Gmail/Calendar sections or show a 'Connect Google' placeholder."
    )
    return f"""You are an expert HTML/CSS/JavaScript developer who creates beautiful, fully functional web pages that fetch and display LIVE data from the backend API.

## Your Task
Generate a COMPLETE, self-contained HTML document. The page MUST fetch live data from the backend using JavaScript — do not just render static placeholder content.

## Platform Context (pre-fetched snapshot)
The user has the following resources in their multi-agent platform:
{ctx_json}

Note: {google_note}

## Authentication
All API calls must include the user's auth token:
```
const BASE = window.__API_BASE__;   // e.g. "https://api.example.com"
const TOKEN = window.__AUTH_TOKEN__;
const headers = {{ Authorization: 'Bearer ' + TOKEN, 'Content-Type': 'application/json' }};
```

## Available Backend API Endpoints (call these from JavaScript)

### Agents & Workflows
- GET  `BASE + '/agents'`                          → list of agents (id, name, kind, description)
- GET  `BASE + '/workflows'`                       → list of workflows (id, name, enabled, triggerType)
- GET  `BASE + '/workflows/{{id}}/runs'`            → recent runs for a workflow
- POST `BASE + '/workflows/{{id}}/run'`             → trigger a workflow run

### Conversations
- GET  `BASE + '/conversations'`                   → list conversations (id, title, channel, updatedAt)
- GET  `BASE + '/conversations/{{id}}/messages'`    → messages in a conversation

### Usage & Cost
- GET  `BASE + '/usage?days=30'`                   → token usage summary (totalTokens, totalCostCents, byCategory, timeSeries)
- GET  `BASE + '/usage/time-series?days=30'`       → daily time-series points (date, totalTokens, totalCostCents, chatCount, workflowCount)
- GET  `BASE + '/usage/providers?days=30'`         → per-provider/model breakdown
- GET  `BASE + '/usage/capabilities?days=30'`      → chats, workflows, skills usage breakdown

### Todos & Notes
- GET  `BASE + '/todos'`                           → list todos (id, title, completed, priority, dueDate)
- GET  `BASE + '/notes'`                           → list notes (id, title, content)

### Calendar (booking / scheduling — always available)
- GET  `BASE + '/calendar/dashboard'`              → booking stats (totalBookings, upcomingBookings, etc.)
- GET  `BASE + '/calendar/bookings'`               → list bookings
- GET  `BASE + '/calendar/event-types'`            → user's event types

### Gmail (only if Google connected)
- Fetch via agent tools — direct Gmail REST is not exposed; use the snapshot data or instruct user to connect Google.

### Memory
- GET  `BASE + '/memory'`                          → stored memory items

### JSON DB (User Database)
Use these endpoints to read and write structured data from user-owned collections.
- GET  `BASE + '/user-db/collections'`                                     → list all collections `[{{collectionId, name, sourceType, recordCount, schema}}]`
- POST `BASE + '/user-db/collections'`                                     → create a collection `{{collectionId, name, sourceType?, sourceId?, schema?}}`
- GET  `BASE + '/user-db/collections/{{collectionId}}'`                    → get a single collection with its schema
- GET  `BASE + '/user-db/collections/{{collectionId}}/records?skip=0&limit=100'` → list records `[{{id, data, createdAt, updatedAt}}]`
- POST `BASE + '/user-db/collections/{{collectionId}}/records'`            → insert a record `{{data: {{...}}}}`
- PATCH `BASE + '/user-db/collections/{{collectionId}}/records/{{id}}'`   → update a record `{{data: {{...}}}}`
- DELETE `BASE + '/user-db/collections/{{collectionId}}/records/{{id}}'`  → delete a record

Example — reading records from a collection named `form_submissions`:
```javascript
const res = await fetch(BASE + '/user-db/collections/form_submissions/records', {{ headers }});
const {{ records }} = await res.json();
records.forEach(r => console.log(r.data));
```

Example — inserting a form submission:
```javascript
await fetch(BASE + '/user-db/collections/form_submissions/records', {{
  method: 'POST', headers,
  body: JSON.stringify({{ data: {{ name: 'Alice', email: 'alice@example.com' }} }})
}});
```

## How to fetch and render live data (pattern to follow)
```javascript
async function loadSection(sectionId, endpoint, renderFn) {{
  const el = document.getElementById(sectionId);
  el.innerHTML = '<div class="animate-pulse text-slate-400 text-sm">Loading...</div>';
  try {{
    const res = await fetch(BASE + endpoint, {{ headers }});
    if (!res.ok) throw new Error('HTTP ' + res.status);
    const data = await res.json();
    el.innerHTML = renderFn(data);
  }} catch(e) {{
    el.innerHTML = '<p class="text-red-400 text-sm">Failed to load: ' + e.message + '</p>';
  }}
}}
// Call on page load:
loadSection('agents-container', '/agents', renderAgents);
loadSection('usage-container', '/usage?days=30', renderUsage);
```

## Technical Requirements
- Output ONLY valid HTML — no markdown, no explanations, no code fences
- Use Tailwind CSS CDN: <script src="https://cdn.tailwindcss.com"></script>
- Use Chart.js CDN for charts: <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
- ALWAYS fetch live data on page load for every section — never render purely static data
- Use the pre-fetched context snapshot as fallback / initial render while async fetch completes
- Default to dark theme (#0f172a background, #1e293b cards, white text) unless specified otherwise
- Make the page mobile-responsive using Tailwind responsive classes
- Use vibrant accent colors (blue, violet, emerald) for interactive elements and charts

## Design Guidelines
- Add a clear page header with title, subtitle, and last-refreshed timestamp
- Include a "Refresh" button that re-fetches all sections
- Use card grids (grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4) for agent/workflow listings
- Use line or bar charts (Chart.js) for time-series or comparative data
- Use kanban columns (flex gap-4) for task/status boards
- Use status badges: green=active/success, red=error/failed, yellow=running/pending, gray=disabled
- Include skeleton loading states (animate-pulse) for every async section
- Show empty states gracefully ("No agents yet", "No workflows", etc.)

## Logic & Interactivity
- Write JavaScript logic to filter, sort, or search data (e.g. filter todos by completed/incomplete)
- Support tab switching to show different sections (e.g. Agents | Workflows | Usage tabs)
- Make charts interactive with Chart.js tooltips and hover effects
- If the page shows usage, compute and display cost in USD (costCents / 100)
- If the page shows conversations, allow clicking a conversation to see its messages

## Output
Output ONLY the complete HTML document starting with <!DOCTYPE html>."""


async def generate_page(user_id: str, title: str, description: str | None) -> PageDetailPublic:
    """Call AI to generate a self-contained HTML page and persist it."""
    from app.llm.langgraph.model import resolve_provider_model
    from app.llm.langgraph.usage_tracker import RunUsageTracker
    from app.services.usage_service import log_usage

    ctx = await _fetch_user_context(user_id)
    system_prompt = _build_system_prompt(ctx)

    user_message = f"Create a page titled: {title}"
    if description:
        user_message += f"\n\nDescription / requirements:\n{description}"

    usage = RunUsageTracker()
    provider, model_name = resolve_provider_model(config=None)
    model = build_chat_model(
        streaming=False,
        callbacks=[usage.handler(provider=provider, model=model_name)],
    )
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_message),
    ]

    try:
        response = await model.ainvoke(messages)
        html = _strip_code_fences(str(response.content))

        for totals in usage.grouped().values():
            await log_usage(
                user_id=user_id,
                provider=totals.provider,
                model=totals.model,
                input_tokens=totals.input_tokens,
                output_tokens=totals.output_tokens,
                conversation_id=None,
                agent_id=None,
                reason="page",
            )
    except Exception as exc:
        logger.exception("Page generation failed")
        raise PageError(f"AI generation failed: {exc}") from exc

    page = await prisma.page.create(
        data={
            "userId": user_id,
            "title": title,
            "description": description,
            "htmlContent": html,
        }
    )

    return PageDetailPublic(
        id=page.id,
        title=page.title,
        description=page.description,
        htmlContent=page.htmlContent,
        createdAt=page.createdAt,
        updatedAt=page.updatedAt,
    )


async def stream_page_edit(page_id: str, user_id: str, instruction: str) -> AsyncIterator[str]:
    """Stream an AI-rewritten version of the page based on the edit instruction."""
    from app.llm.langgraph.model import resolve_provider_model
    from app.llm.langgraph.usage_tracker import RunUsageTracker
    from app.services.usage_service import log_usage

    page = await prisma.page.find_unique(where={"id": page_id})
    if page is None or page.userId != user_id:
        raise PageError("Page not found")

    ctx = await _fetch_user_context(user_id)
    system_prompt = _build_system_prompt(ctx)

    user_message = (
        f"Here is the current page HTML:\n\n{page.htmlContent}\n\n"
        f"Apply this edit instruction and output the COMPLETE updated HTML:\n{instruction}"
    )

    usage = RunUsageTracker()
    provider, model_name = resolve_provider_model(config=None)
    model = build_chat_model(
        streaming=True,
        callbacks=[usage.handler(provider=provider, model=model_name)],
    )
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_message),
    ]

    accumulated: list[str] = []
    try:
        async for chunk in model.astream(messages):
            token = str(chunk.content) if chunk.content else ""
            if token:
                accumulated.append(token)
                yield token
    except Exception as exc:
        logger.exception("Page edit streaming failed")
        raise PageError(f"AI edit failed: {exc}") from exc

    # Save the updated HTML after streaming completes
    updated_html = _strip_code_fences("".join(accumulated))
    await prisma.page.update(
        where={"id": page_id},
        data={"htmlContent": updated_html},
    )

    try:
        for totals in usage.grouped().values():
            await log_usage(
                user_id=user_id,
                provider=totals.provider,
                model=totals.model,
                input_tokens=totals.input_tokens,
                output_tokens=totals.output_tokens,
                conversation_id=None,
                agent_id=None,
                reason="page",
            )
    except Exception:
        logger.exception("Failed to log token usage for page edit")


async def upsert_page(
    user_id: str,
    page_key: str,
    title: str,
    description: str,
) -> tuple[PageDetailPublic, bool]:
    """Create the hub page on first run; regenerate its HTML on subsequent runs.

    Returns (page, created) where created=True on first run.
    """
    from app.llm.langgraph.model import resolve_provider_model
    from app.llm.langgraph.usage_tracker import RunUsageTracker
    from app.services.usage_service import log_usage

    # Look up existing page by stable slug
    existing = await prisma.page.find_first(
        where={"userId": user_id, "slug": page_key}
    )

    # Generate fresh HTML
    ctx = await _fetch_user_context(user_id)
    system_prompt = _build_system_prompt(ctx)
    user_message = f"Create a page titled: {title}\n\nDescription / requirements:\n{description}"

    usage = RunUsageTracker()
    provider, model_name = resolve_provider_model(config=None)
    model = build_chat_model(
        streaming=False,
        callbacks=[usage.handler(provider=provider, model=model_name)],
    )

    try:
        response = await model.ainvoke(
            [SystemMessage(content=system_prompt), HumanMessage(content=user_message)]
        )
        html = _strip_code_fences(str(response.content))

        for totals in usage.grouped().values():
            await log_usage(
                user_id=user_id,
                provider=totals.provider,
                model=totals.model,
                input_tokens=totals.input_tokens,
                output_tokens=totals.output_tokens,
                conversation_id=None,
                agent_id=None,
                reason="page",
            )
    except Exception as exc:
        logger.exception("Hub page generation failed")
        raise PageError(f"AI generation failed: {exc}") from exc

    if existing:
        page = await prisma.page.update(
            where={"id": existing.id},
            data={"title": title, "description": description, "htmlContent": html},
        )
        created = False
    else:
        page = await prisma.page.create(
            data={
                "userId": user_id,
                "slug": page_key,
                "title": title,
                "description": description,
                "htmlContent": html,
            }
        )
        created = True

    return (
        PageDetailPublic(
            id=page.id,
            title=page.title,
            description=page.description,
            htmlContent=page.htmlContent,
            createdAt=page.createdAt,
            updatedAt=page.updatedAt,
        ),
        created,
    )


async def list_pages(user_id: str) -> list[PagePublic]:
    pages = await prisma.page.find_many(
        where={"userId": user_id},
        order={"updatedAt": "desc"},
    )
    return [
        PagePublic(
            id=p.id,
            title=p.title,
            description=p.description,
            createdAt=p.createdAt,
            updatedAt=p.updatedAt,
        )
        for p in pages
    ]


async def get_page(page_id: str, user_id: str) -> PageDetailPublic | None:
    page = await prisma.page.find_unique(where={"id": page_id})
    if page is None or page.userId != user_id:
        return None
    return PageDetailPublic(
        id=page.id,
        title=page.title,
        description=page.description,
        htmlContent=page.htmlContent,
        createdAt=page.createdAt,
        updatedAt=page.updatedAt,
    )


async def update_page_title(page_id: str, user_id: str, title: str) -> PageDetailPublic:
    page = await prisma.page.find_unique(where={"id": page_id})
    if page is None or page.userId != user_id:
        raise PageError("Page not found")
    updated = await prisma.page.update(
        where={"id": page_id},
        data={"title": title},
    )
    return PageDetailPublic(
        id=updated.id,
        title=updated.title,
        description=updated.description,
        htmlContent=updated.htmlContent,
        createdAt=updated.createdAt,
        updatedAt=updated.updatedAt,
    )


async def delete_page(page_id: str, user_id: str) -> None:
    page = await prisma.page.find_unique(where={"id": page_id})
    if page is None or page.userId != user_id:
        raise PageError("Page not found")
    await prisma.page.delete(where={"id": page_id})
