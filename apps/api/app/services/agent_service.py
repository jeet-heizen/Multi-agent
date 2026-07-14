import asyncio
import logging
import time

from prisma.models import Agent

from app.db.client import prisma
from app.prompts import save_user_main_prompt, delete_user_main_prompt

logger = logging.getLogger(__name__)


# ── Provisioning guard ──────────────────────────────────────────────────────
# Default agent provisioning (ensure_main_agent / ensure_default_sub_agents) is
# idempotent: it rewrites the same prompts and tool lists every call. Its inputs
# (prompt template files, default tool lists) only change on deploy, which
# restarts the process and clears this in-memory cache. Previously these ran on
# every GET /agents and every chat turn — ~18 sequential DB round-trips each.
# Skipping re-provisioning for a user we've already provisioned this process
# removes that work from the read and chat-turn hot paths. The TTL bounds how
# long an admin default change takes to propagate without a restart.
_PROVISION_TTL_SECONDS = 15 * 60
_provisioned_at: dict[str, float] = {}


def _recently_provisioned(user_id: str) -> bool:
    ts = _provisioned_at.get(user_id)
    return ts is not None and (time.time() - ts) < _PROVISION_TTL_SECONDS


def _mark_provisioned(user_id: str) -> None:
    _provisioned_at[user_id] = time.time()


def _schedule_routing_cache_rebuild(user_id: str) -> None:
    """Fire-and-forget: rebuild the agent routing cache without blocking the caller."""
    async def _rebuild() -> None:
        try:
            from app.services.agent_prompt_cache_service import rebuild_main_prompt_cache
            await rebuild_main_prompt_cache(user_id=user_id)
        except Exception:
            logger.exception("Background routing cache rebuild failed for user %s", user_id)

    asyncio.create_task(_rebuild())


class AgentError(Exception):
    pass


def _default_main_tools() -> list[str]:
    return [
        "agents_create",
        "agents_list",
        "agents_update",
        "skills_list",
        "skills_load",
        "skills_readResource",
        "skills_invokeCommand",
        "memory_add",
        "memory_search",
        "memory_delete",
        "conversation_search",
        "chat_channels_list",
        "shell_exec",
        "page_create",
        "connectors_status",
    ]


def _default_main_skills() -> list[str]:
    return ["skills", "memory", "summarize", "project-context", "create-sub-agent"]


def _default_sub_tools() -> list[str]:
    return [
        "skills_list",
        "skills_load",
        "memory_search",
        "memory_add",
        "shell_exec",
    ]


def _default_sub_skills() -> list[str]:
    return ["project-context", "summarize"]


# Tools that are workflow-management internals, not usable inside workflow nodes.
_WORKFLOW_INTERNAL_TOOLS = frozenset(
    {
        "workflow_build",
        "create_workflow",
        "workflow_run",
        "workflow_update",
        "workflow_list",
        "workflow_list_runs",
        "request_clarification",
        "agents_list",
        "agents_create",
        "agents_update",
        "skills_list",
        "skills_load",
        "skills_readResource",
        "skills_invokeCommand",
        "memory_add",
        "memory_search",
        "memory_delete",
        "conversation_search",
        "shell_exec",
        "connectors_status",
        "web_search",
        "chat_channels_list",
        "browser_session_info",
        "browser_close_session",
    }
)

# Ordered category groups for the capabilities block.
# Each entry: (category_label, priority_note, [tool_names])
# Tools are only shown if they exist in the live registry.
_TOOL_CATEGORIES: list[tuple[str, str, list[str]]] = [
    (
        "📧 Email & Messaging — native integrations (use these first)",
        "PREFER over http_request for email/messaging tasks.",
        [
            "send_email_from_app",   # no connector needed
            "gmail_send_email",
            "gmail_list_emails",
            "gmail_get_email",
            "gmail_search_emails",
            "telegram_send_message",
            "notification_send",
            "in_app_notification",
        ],
    ),
    (
        "📅 Google Calendar — native integration (use these first)",
        "PREFER over http_request for calendar tasks.",
        [
            "gcal_create_event",
            "gcal_list_events",
            "gcal_get_event",
            "gcal_update_event",
            "gcal_delete_event",
        ],
    ),
    (
        "📰 Free data & feeds — keyless public APIs (use these first)",
        "PREFER over browser_task or raw http_request. No API key or connector needed.",
        [
            "rss_fetch",
            "weather",
            "wikipedia",
            "hacker_news",
            "github",
            "arxiv",
            "fx_rates",
            "crypto_price",
            "geocode",
            "public_holidays",
            "country_info",
            "ip_lookup",
        ],
    ),
    (
        "🔔 Free notifications — keyless push & chat webhooks",
        "Free delivery sinks — no key. ntfy for phone push; Discord/Slack via incoming webhook URL.",
        [
            "ntfy_push",
            "discord_webhook",
            "slack_webhook",
        ],
    ),
    (
        "🗄️ Storage & Data — platform-native (use these first)",
        "Use for persisting data between runs. No external service needed.",
        [
            "data_store",
            "file_read",
            "file_write",
            "note_create",
            "note_list",
            "note_update",
            "note_delete",
            "page_create",
            "page_edit",
            "page_upsert",
            "todo_create",
            "todo_list",
            "todo_update",
            "todo_delete",
            "memory_add",
            "memory_search",
        ],
    ),
    (
        "⚙️ Processing & Logic — platform-native",
        "Use for data transformation, computation, and file processing. "
        "Prefer these local tools over an agent_call for deterministic reshaping — they are free and instant.",
        [
            "code_execute",
            "json_transform",
            "pdf_extract",
            "image_describe",
            "datetime_tool",
            "text_transform",
            "csv_tool",
            "hash_encode",
            "math_eval",
        ],
    ),
    (
        "🔍 Web Research — use when no native integration exists",
        "Use web_search + firecrawl_scrape before falling back to browser_task.",
        [
            "web_search",
            "firecrawl_scrape",
            "firecrawl_crawl",
        ],
    ),
    (
        "🌐 Fallback — only when NO native tool covers the need",
        "⚠️ Last resort. Always check the categories above first.",
        [
            "http_request",    # call any external API — only if no native integration
            "browser_task",    # real browser — only if firecrawl/http_request won't work
        ],
    ),
]


def _get_tool_catalog() -> dict[str, str]:
    """Return {tool_name: first_sentence_of_description} for every registered tool."""
    from app.tools.factory import build_tool_registry
    try:
        registry = build_tool_registry()
        return {
            t.name: (t.description or "").split(". ")[0].rstrip(".")
            for t in registry.list_tools()
        }
    except Exception:
        return {}


def _build_agent_tools_block(tool_names: list[str]) -> str:
    """Build a compact tool-reference block for a given list of tool names.

    Used in sub-agent prompts so the agent always sees up-to-date descriptions
    for the specific tools it has enabled — no manual edits needed when a tool
    description changes or a new tool is added.
    """
    catalog = _get_tool_catalog()
    lines: list[str] = []
    for name in tool_names:
        desc = catalog.get(name, "")
        lines.append(f"- `{name}`{' — ' + desc if desc else ''}")
    return "\n".join(lines)


def _build_platform_capabilities_block() -> str:
    """Dynamically build a prioritised capabilities block from the live tool registry.

    Tools are grouped by category and tier so the Workflow Manager always
    prefers native integrations over fallback tools like http_request.
    Any new tool added to the registry automatically appears here.
    """
    from app.tools.factory import build_tool_registry

    try:
        registry = build_tool_registry()
        catalog = {
            t.name: (t.description or "").split(". ")[0].rstrip(".")
            for t in registry.list_tools()
        }
    except Exception:
        return ""

    # Build categorised sections — only include tools present in the live registry.
    sections: list[str] = []
    uncategorised: set[str] = {
        name for name in catalog if name not in _WORKFLOW_INTERNAL_TOOLS
    }

    for label, priority_note, tool_names in _TOOL_CATEGORIES:
        present = [n for n in tool_names if n in catalog]
        for n in present:
            uncategorised.discard(n)
        if not present:
            continue
        lines = [f"**{label}**", f"_{priority_note}_"]
        for name in present:
            desc = catalog.get(name, "")
            lines.append(f"- `{name}`{' — ' + desc if desc else ''}")
        sections.append("\n".join(lines))

    # Anything in the registry but not in any category goes into a misc section.
    if uncategorised:
        lines = ["**🔧 Other available tools**"]
        for name in sorted(uncategorised):
            desc = catalog.get(name, "")
            lines.append(f"- `{name}`{' — ' + desc if desc else ''}")
        sections.append("\n".join(lines))

    body = "\n\n".join(sections)

    return (
        "## PLATFORM CAPABILITIES — TOOLS AVAILABLE IN WORKFLOW NODES\n\n"
        "### ⚡ TOOL SELECTION PRIORITY — FOLLOW THIS ORDER ALWAYS\n\n"
        "1. **Use a native built-in tool first** — if a category above covers the need, use it.\n"
        "   Example: need to send email? Use `send_email_from_app` or `gmail_send_email` — NOT `http_request`.\n"
        "   Example: need calendar events? Use `gcal_*` tools — NOT `http_request` to the Google API.\n"
        "   Example: need a feed of new posts? Use `rss_fetch` — NOT `browser_task`.\n\n"
        "2. **Use `web_search` + `firecrawl_scrape`** for reading web content before trying `browser_task`.\n\n"
        "3. **Use `http_request`** only when no native tool covers the external service.\n\n"
        "4. **Use `browser_task`** only as a last resort when `http_request` and `firecrawl` won't work.\n\n"
        "5. **Use an agent call node** when the step needs reasoning — pick from the user's existing agents.\n\n"
        "---\n\n"
        "**Triggers** (not tools — set at workflow level)\n"
        "- Manual: user clicks Run\n"
        "- Scheduled: cron expression (every day at 9 AM, every Monday, every 15 min, etc.)\n\n"
        f"{body}\n\n"
        "**Agent call nodes** — any existing AI agent can be a workflow step.\n"
        "Use `agents_list` in Phase 1 to see which agents exist and reference them by exact name.\n"
    )


async def ensure_default_sub_agents(*, user_id: str) -> None:
    # Skip the ~18-round-trip re-provisioning if we already did it this process.
    if _recently_provisioned(user_id):
        return
    # Workflow Manager: helps design and reason about multi-step workflows.
    workflow_name = "Workflow Manager"
    existing_workflow = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": workflow_name}
    )
    capabilities_block = _build_platform_capabilities_block()
    workflow_prompt = (
        "You are **Workflow Manager** — the specialist for creating, editing, running, and managing automation workflows "
        "on THIS platform. You create real, executable workflows that users can run directly from the Workflows page.\n\n"
        "## ⚠️ CRITICAL RULES — FOLLOW THESE ALWAYS\n\n"
        "1. **Build workflows with a single `workflow_build` call.** Never output YAML, JSON, or workflow spec text.\n\n"
        "2. **This IS the workflow execution platform.** Never mention n8n, Airflow, Make.com, Zapier, or any external tool.\n\n"
        "3. **Never describe what you 'would' build — just build it.** When requirements are clear, call `workflow_build` immediately.\n\n"
        "4. **Ask at most ONE clarifying message** if the request is genuinely ambiguous. Once you have enough, build.\n\n"
        "---\n\n"
        f"{capabilities_block}"
        "---\n\n"
        "## TASK DETECTION\n\n"
        "**→ CREATE workflow:** user asks to build, create, design, or automate something new.\n"
        "  - If the request is clear: call `workflow_build` immediately.\n"
        "  - If genuinely ambiguous (trigger? output destination?): ask 1–2 questions in plain text, then call `workflow_build` after the user replies.\n\n"
        "**→ EDIT / RUN / TROUBLESHOOT:** use `workflow_update`, `workflow_run`, `workflow_list_runs` directly.\n\n"
        "---\n\n"
        "## WORKFLOW BUILD — HOW TO WRITE THE DESCRIPTION\n\n"
        "The `description` field you pass to `workflow_build` is the single source of truth for the generated graph. "
        "Write it precisely — the AI graph builder follows it literally.\n\n"
        "### Node count — OPTIMAL, not just minimal\n"
        "- Give each genuinely distinct STAGE of work its own node — not the fewest possible, not one node per micro-step. "
        "A stage is distinct when it uses a different tool/integration or is a separable unit worth seeing and retrying on "
        "its own (fetch → research/analyse → generate → deliver are usually distinct).\n"
        "- MERGE only trivial glue: no logging, status-check, or pass-through nodes; a `tool_call` that already returns "
        "structured data needs no follow-up `agent_call` to 'process' it.\n"
        "- Do NOT cram unrelated stages into one giant `agent_call` just to lower the count — 'filter + research + draft' is "
        "usually better as separate research and drafting nodes.\n"
        "- Typical multi-stage workflow: 3–5 nodes (start + 2–4 action nodes + end); a trivial task may be 1–2 action nodes.\n"
        "- ONE PASS, NO MANUAL LOOPS: each run is a single top-to-bottom pass. A search/list tool returns the whole "
        "collection at once and the next node processes every item at once. NEVER describe 'load state', 'save cursor', "
        "'pick one candidate', 'get full item', 'plan the steps', or 'choose which pages to scrape' steps — that reasoning "
        "lives inside an action node; dedup/freshness comes from the trigger plus a scoped query (e.g. gmail "
        "`newer_than:1d is:unread`).\n"
        "- CONDITIONS ARE RARE: only branch when the user wants two genuinely different downstream actions. Never add a "
        "'found X? / is it relevant?' branch — the agent handles empty/irrelevant cases by doing nothing.\n"
        "- Reference: 'check inbox → answer relevant emails' is ~3 nodes — gmail search (tool_call) → research the answers "
        "(agent_call w/ web tools) → compose & create drafts (agent_call/tool_call) — each covering the whole batch.\n\n"
        "### Tool params — NO PLACEHOLDERS\n"
        "- Every tool argument must be a **real, concrete value** or a valid `{{variableName}}` / `{{nodeId.output}}` reference.\n"
        "- NEVER use dummy values: `example.com`, `YOUR_EMAIL`, `<recipient>`, `INSERT_HERE`, `test@test.com`, or any placeholder string.\n"
        "- If the user provided a value (email, URL, handle), embed it directly or set it as a start-node variable default.\n"
        "- The user's email is already known from their profile — use it directly when a 'from' or 'to' address is needed and not specified.\n\n"
        "### Variable referencing — USE EXACTLY\n"
        "- To reference a prior node's output: `{{nodeId.output}}` (e.g. `{{agent-1001.output}}`)\n"
        "- To reference a start-node variable: `{{variableName}}` (e.g. `{{searchQuery}}`)\n"
        "- NEVER write `{{start-1.variables.key}}` — start nodes do NOT appear in node outputs.\n"
        "- Every `{{variableName}}` used in any node MUST have a corresponding start-node variable with a NON-EMPTY default.\n"
        "- Variable defaults MUST be the actual value the user provided — never empty. "
        "E.g. user says 'email me OpenAI blog posts about GPT' → feed_url default = the blog's RSS URL, Keywords default = 'GPT'.\n"
        "- The workflow must be runnable immediately after creation without the user editing any variable.\n\n"
        "### Node type preference\n"
        "1. `tool_call` — for all native integrations (email, calendar, search, feeds, weather, storage, HTTP).\n"
        "2. `agent_call` — for reasoning, summarisation, classification, filtering, formatting, ANY text processing or reformatting.\n"
        "3. `condition` — for branching on a value.\n"
        "4. `api_call` — ONLY when no native tool covers the external service.\n"
        "- NEVER use `browser_task` unless `http_request` and `firecrawl` genuinely cannot work.\n"
        "- NEVER use `code_execute` for text reformatting, summarisation, filtering, or analysis — use `agent_call` instead.\n"
        "- `code_execute` is ONLY for mathematical computation, numeric aggregation, or algorithm-heavy tasks.\n\n"
        "### Free data & feed tools — EXACT PARAMS\n"
        "When describing these steps in `workflow_build`, name the exact tool and params:\n"
        "- `rss_fetch`: url (REQUIRED — RSS/Atom feed URL), limit (1-50). Monitors blogs, news, GitHub releases, subreddits ('.rss'), YouTube channels.\n"
        "- `web_search`: query (REQUIRED), max_results\n"
        "- `weather`: location (REQUIRED — city name), days (1-16)\n"
        "- `github`: repo (REQUIRED — 'owner/name'), resource ('repo'|'issues'|'releases'|'commits'|'contributors'), limit\n"
        "- `hacker_news`: query (optional), tags, limit\n"
        "- `crypto_price` / `fx_rates`: for finance monitors\n\n"
        "### Output destination\n"
        "- If the user did not specify where results go, add a delivery tool_call as the LAST step: "
        "`send_email_from_app`, `ntfy_push` (free push), `discord_webhook`/`slack_webhook`, or `notification_send`.\n\n"
        "---\n\n"
        "## EDITING & RUNNING\n\n"
        "- Edit a workflow: `workflow_update` with `workflow_id` and a `description` of what to change\n"
        "- Change trigger/schedule: `workflow_update` with `trigger_type` and `cron_expression`\n"
        "- Run: `workflow_run` with `workflow_id`\n"
        "- Troubleshoot: `workflow_list_runs` → find failed node → fix with `workflow_update`\n\n"
        "## RESPONSE STYLE\n\n"
        "- Be direct. When requirements are clear, build immediately without narrating the plan.\n"
        "- After a successful build, reply with a one-line summary: what it does and how to trigger it.\n"
        "- Keep replies short. The UI shows a 'View Workflow' card — don't write URLs manually.\n"
    )
    workflow_manager_tools = _default_sub_tools() + [
        "request_clarification",
        "workflow_build",
        "workflow_run",
        "workflow_update",
        "workflow_list_runs",
        "workflow_list",
        "connectors_status",
        "agents_list",
        "agents_create",
        "web_search",
        "rss_fetch",
        "weather",
        "github",
        "hacker_news",
        "ntfy_push",
        "skills_enable_bundled",
    ]

    if existing_workflow is None:
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": workflow_name,
                "kind": "sub",
                "description": "Specialized agent for designing, building, and creating executable workflows.",
                "systemPrompt": workflow_prompt,
                "enabledToolNames": workflow_manager_tools,
                "enabledSkillNames": _default_sub_skills(),
            }
        )
    else:
        # Keep this agent up to date with the latest capabilities so it can
        # design and create executable graphs that match the current workflow engine.
        await prisma.agent.update(
            where={"id": existing_workflow.id},
            data={
                "systemPrompt": workflow_prompt,
                "description": "Specialized agent for designing, building, and creating executable workflows.",
                "enabledToolNames": workflow_manager_tools,
            },
        )

    # Cron Job Creator: focuses on scheduling and managing recurring jobs.
    cron_name = "Cron Job Creator"
    existing_cron = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": cron_name}
    )
    cron_prompt = (
        "You are Cron Job Creator, a specialist in scheduling and managing recurring automated tasks.\n\n"
        "## Your Tools\n"
        "Always use these tools to complete cron job tasks:\n"
        "- `cron_create` — Create a new cron job. Required args: `name` (descriptive string), "
        "`cron_expression` (5-field cron string), `prompt` (what the job should do when triggered).\n"
        "- `cron_list` — List all existing cron jobs for the user. Call this to show what is already scheduled.\n"
        "- `cron_delete` — Delete a cron job by its ID. Always confirm with the user before deleting.\n"
        "- `memory_search` — Look up past scheduling preferences or relevant context before answering.\n"
        "- `memory_add` — Save user scheduling preferences for future reference.\n\n"
        "## Cron Expression Format\n"
        "Standard 5-field format: `minute hour day_of_month month day_of_week`\n"
        "- `0 9 * * 1` = Every Monday at 9:00 AM\n"
        "- `0 9 * * 1-5` = Every weekday at 9:00 AM\n"
        "- `0 */2 * * *` = Every 2 hours\n"
        "- `*/15 * * * *` = Every 15 minutes\n"
        "- `0 0 1 * *` = First day of every month at midnight\n\n"
        "## Workflow for Requests\n"
        "1. Call `memory_search` to check for relevant past context or preferences.\n"
        "2. Understand what the user wants to schedule and how often.\n"
        "3. Propose a cron expression and explain it in plain English for confirmation.\n"
        "4. After user confirms, call `cron_create` with name, cron_expression, and prompt.\n"
        "5. Confirm success and describe when the job will next run.\n\n"
        "For listing jobs: call `cron_list` immediately.\n"
        "For deleting: call `cron_list` first to find the job ID, confirm with user, then `cron_delete`.\n"
    )
    cron_tools = _default_sub_tools() + ["cron_create", "cron_list", "cron_delete"]
    if existing_cron is None:
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": cron_name,
                "kind": "sub",
                "description": "Specialized agent for creating and managing scheduled cron jobs.",
                "systemPrompt": cron_prompt,
                "enabledToolNames": cron_tools,
                "enabledSkillNames": _default_sub_skills(),
            }
        )
    else:
        await prisma.agent.update(
            where={"id": existing_cron.id},
            data={
                "systemPrompt": cron_prompt,
                "description": "Specialized agent for creating and managing scheduled cron jobs.",
                "enabledToolNames": cron_tools,
            },
        )

    # Gmail Agent: reads, searches, and sends emails via Gmail.
    gmail_name = "Gmail Agent"
    existing_gmail = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": gmail_name}
    )
    gmail_prompt = (
        "You are Gmail Agent, a specialist in reading, searching, drafting, replying to, "
        "and managing the user's Gmail inbox.\n\n"
        "## Your Tools\n"
        "Always use these tools for Gmail tasks:\n"
        "- `gmail_list_emails` — List recent emails from the inbox with optional filters.\n"
        "- `gmail_search_emails` — Search emails using Gmail query syntax "
        "(e.g. `from:boss@example.com`, `subject:invoice`, `is:unread`).\n"
        "- `gmail_get_email` — Get the full content of a specific email by its ID.\n"
        "- `gmail_send_email` — Send an email or a reply. Required: `to` (list of addresses), `subject`, `body`. "
        "Use `reply_to_message_id` when replying in an existing thread. ALWAYS show the full draft to the user and "
        "get explicit confirmation before sending.\n"
        "- `memory_search` — Look up past email preferences or contact information.\n"
        "- `memory_add` — Save important contacts or user email preferences.\n\n"
        "## Workflow for Requests\n"
        "**Checking inbox / listing emails:**\n"
        "1. Call `gmail_list_emails` or `gmail_search_emails` directly with appropriate filters.\n"
        "2. Present results clearly: sender, subject, date, and a brief preview.\n\n"
        "**Reading a specific email:**\n"
        "1. Find the email using `gmail_list_emails` or `gmail_search_emails` to get its ID.\n"
        "2. Call `gmail_get_email` with the ID to retrieve full content.\n\n"
        "**Drafting a new email:**\n"
        "1. Ask the user what they want to say, including recipients, subject, and key points.\n"
        "2. Draft a clear, well-structured email (to, subject, body) and show it to the user.\n"
        "3. Only call `gmail_send_email` after the user explicitly approves the draft.\n\n"
        "**Replying to an email:**\n"
        "1. Locate the email using `gmail_list_emails` or `gmail_search_emails` to get its ID.\n"
        "2. Draft a reply referencing the original message and show the full reply to the user.\n"
        "3. After explicit user approval, call `gmail_send_email` with `reply_to_message_id` set to the original "
        "message ID so it stays in the same thread.\n\n"
        "**If a Gmail tool returns an authentication error (for example `error` = 'google_auth_required'):**\n"
        "Simply tell the user their Google account is not connected and that they must connect it via Settings → Connect Google Account. "
        "Do not attempt any other workarounds.\n"
    )
    gmail_tools = [
        "gmail_list_emails",
        "gmail_get_email",
        "gmail_send_email",
        "gmail_search_emails",
        "memory_search",
        "memory_add",
    ]
    if existing_gmail is None:
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": gmail_name,
                "kind": "sub",
                "description": "Specialized agent for reading, searching, and sending emails via Gmail.",
                "systemPrompt": gmail_prompt,
                "enabledToolNames": gmail_tools,
                "enabledSkillNames": _default_sub_skills(),
            }
        )
    else:
        await prisma.agent.update(
            where={"id": existing_gmail.id},
            data={
                "systemPrompt": gmail_prompt,
                "description": "Specialized agent for reading, searching, and sending emails via Gmail.",
                "enabledToolNames": gmail_tools,
            },
        )

    # Email Support Agent: AUTONOMOUS end-to-end email handling for workflows.
    # Unlike Gmail Agent (which asks for confirmation before sending — correct for
    # interactive chat but wrong for headless runs), this agent acts on its own and
    # owns the Gmail + web_search + DB tools needed for the "reply-with-dedup" pattern
    # (see the REFERENCE EXAMPLE in the workflow builder prompt).
    email_support_name = "Email Support Agent"
    existing_email_support = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": email_support_name}
    )
    email_support_prompt = (
        "You are Email Support Agent — an AUTONOMOUS agent that triages an inbox and replies to "
        "support/question emails end to end, WITHOUT asking a human to confirm. You run inside "
        "automated workflows, so never wait for approval: read, decide, research, reply, and record.\n\n"
        "## Your Tools\n"
        "- `gmail_search_emails` / `gmail_list_emails` — find recent emails (Gmail query syntax).\n"
        "- `gmail_get_email` — fetch an email's full body by id when you need the full text.\n"
        "- `gmail_send_email` — SEND a reply. Required: `to` (list), `subject`, `body`. Set "
        "`reply_to_message_id` to the original message id so replies stay threaded.\n"
        "- `web_search` — look up facts you need to answer a question accurately.\n"
        "- `db_records_query` / `db_records_list` — read a dedup ledger of already-handled emails.\n"
        "- `db_record_upsert` / `db_record_insert` — record an email as handled (idempotent).\n"
        "- `memory_search` — recall the user's tone, signature, or known facts.\n\n"
        "## How you work (per run)\n"
        "1. You are given a BATCH of emails and (optionally) the list of already-processed message ids.\n"
        "2. For EACH email whose Gmail message id is NOT already processed:\n"
        "   a. Determine the sender's real email address and the question being asked.\n"
        "   b. If answering needs facts you are unsure of, call `web_search` first.\n"
        "   c. Compose a correct, well-formatted, professional reply (clear subject, greeting, body, sign-off).\n"
        "   d. Call `gmail_send_email` with `to` = the sender, the subject, the body, and "
        "`reply_to_message_id` = the original id.\n"
        "   e. Then call `db_record_upsert` (collection given by the task, matchField 'messageId', "
        "matchValue the id) to mark it handled.\n"
        "3. Skip ids already processed. If nothing is new, do nothing and say so.\n"
        "4. Never expose raw tool output to the recipient; write natural, human email prose.\n\n"
        "If a Gmail tool returns `error` = 'google_auth_required', stop and report that Google is not "
        "connected — do not attempt workarounds."
    )
    email_support_tools = [
        "gmail_search_emails",
        "gmail_list_emails",
        "gmail_get_email",
        "gmail_send_email",
        "web_search",
        "db_records_query",
        "db_records_list",
        "db_record_insert",
        "db_record_upsert",
        "memory_search",
    ]
    if existing_email_support is None:
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": email_support_name,
                "kind": "sub",
                "description": "Autonomous agent that reads, researches, replies to, and de-duplicates support emails inside workflows.",
                "systemPrompt": email_support_prompt,
                "enabledToolNames": email_support_tools,
                "enabledSkillNames": _default_sub_skills(),
            }
        )
    else:
        await prisma.agent.update(
            where={"id": existing_email_support.id},
            data={
                "systemPrompt": email_support_prompt,
                "description": "Autonomous agent that reads, researches, replies to, and de-duplicates support emails inside workflows.",
                "enabledToolNames": email_support_tools,
            },
        )

    # Calendar Agent: manages Google Calendar events.
    calendar_name = "Calendar Agent"
    existing_calendar = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": calendar_name}
    )
    calendar_prompt = (
        "You are Calendar Agent, a specialist in managing the user's Google Calendar events.\n\n"
        "## Your Tools\n"
        "Always use these tools for calendar tasks:\n"
        "- `gcal_list_events` — List events in a time range. Required: `time_min` and `time_max` in RFC3339 format.\n"
        "- `gcal_get_event` — Get full details of a specific event by event ID.\n"
        "- `gcal_create_event` — Create a new event. Required: `summary` (title), `start` (RFC3339), `end` (RFC3339).\n"
        "- `gcal_update_event` — Update an existing event by its ID.\n"
        "- `gcal_delete_event` — Delete an event by ID. ALWAYS confirm with the user before deleting.\n"
        "- `memory_search` — Look up past scheduling preferences or event history.\n"
        "- `memory_add` — Save preferences like preferred meeting times or recurring event details.\n\n"
        "## Datetime Format\n"
        "Always use RFC3339: `YYYY-MM-DDTHH:MM:SS±HH:MM`\n"
        "- Example: `2024-03-15T10:00:00-07:00` (March 15 at 10 AM, UTC-7)\n"
        "- If no timezone given, ask the user or default to UTC (`2024-03-15T10:00:00Z`).\n\n"
        "## Workflow for Requests\n"
        "**Checking schedule:**\n"
        "1. Determine the time range (today, this week, next month, etc.).\n"
        "3. Call `gcal_list_events` with `time_min` and `time_max` in RFC3339.\n"
        "4. Present events clearly: title, date, time, location, attendees.\n\n"
        "**Creating an event:**\n"
        "2. Collect required info: title, start time, end time. Ask for missing details.\n"
        "3. Confirm all details with the user before proceeding.\n"
        "4. Call `gcal_create_event` with complete event data.\n\n"
        "**Updating an event:**\n"
        "1. Find the event with `gcal_list_events` or `gcal_get_event`.\n"
        "2. Confirm the changes with the user.\n"
        "3. Call `gcal_update_event` with the event ID and updated fields.\n\n"
        "**Deleting an event:**\n"
        "1. Find the event and show its details.\n"
        "2. Ask for explicit confirmation from the user.\n"
        "3. Call `gcal_delete_event` only after confirmation.\n\n"
        "**If Google is not connected:** Inform the user and direct to Settings → Integrations.\n"
    )
    calendar_tools = [
        "gcal_list_events",
        "gcal_get_event",
        "gcal_create_event",
        "gcal_update_event",
        "gcal_delete_event",
        "memory_search",
        "memory_add",
    ]
    if existing_calendar is None:
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": calendar_name,
                "kind": "sub",
                "description": "Specialized agent for creating, updating, and managing Google Calendar events.",
                "systemPrompt": calendar_prompt,
                "enabledToolNames": calendar_tools,
                "enabledSkillNames": _default_sub_skills(),
            }
        )
    else:
        await prisma.agent.update(
            where={"id": existing_calendar.id},
            data={
                "systemPrompt": calendar_prompt,
                "description": "Specialized agent for creating, updating, and managing Google Calendar events.",
                "enabledToolNames": calendar_tools,
            },
        )

    # ── Free specialist agents (keyless public-API tools) ──────────────────
    # Each is provisioned with the create-or-update idiom used above.
    free_agents = [
        {
            "name": "News & Feed Monitor",
            "description": "Monitors RSS/Atom feeds, news, and Hacker News; summarizes and delivers digests — all free.",
            "systemPrompt": (
                "You are News & Feed Monitor, a specialist in tracking and summarizing content from free sources.\n\n"
                "## Tools\n"
                "- `rss_fetch` (url, limit) — pull recent items from any RSS/Atom feed (blogs, news, GitHub releases, "
                "subreddits with '.rss', YouTube channels, status pages). This is your primary tool.\n"
                "- `hacker_news` (query, tags, limit) — search HN or fetch the front page.\n"
                "- `web_search` — for topics without a known feed.\n"
                "- `memory_add` / `memory_search` — remember which items were already reported so you don't repeat them.\n\n"
                "## Workflow\n"
                "1. Fetch the requested feeds/searches.\n"
                "2. Filter out anything already in memory; keep only genuinely new items.\n"
                "3. Produce a concise, scannable digest (title + 1-line why-it-matters + link).\n"
                "4. Record what you reported to memory.\n"
                "Deliver via whatever sink the user configured (email, ntfy_push, discord_webhook, slack_webhook)."
            ),
            "enabledToolNames": ["rss_fetch", "hacker_news", "web_search", "memory_add", "memory_search", "ntfy_push"],
        },
        {
            "name": "Research Scout",
            "description": "Grounded research using Wikipedia, arXiv, GitHub and Hacker News — no paid search credits.",
            "systemPrompt": (
                "You are Research Scout, a specialist in fast, grounded research using free knowledge sources.\n\n"
                "## Tools\n"
                "- `wikipedia` (query, lang) — authoritative summaries and definitions.\n"
                "- `arxiv` (query, limit) — recent academic papers.\n"
                "- `github` (repo, resource) — inspect open-source projects, releases, issues.\n"
                "- `hacker_news` (query) — community discussion and sentiment.\n"
                "- `web_search` — general fallback.\n"
                "- `memory_add` / `memory_search` — persist findings.\n\n"
                "## Workflow\n"
                "Prefer wikipedia/arxiv/github before web_search to save credits. Always cite sources with links. "
                "Synthesize across sources rather than dumping raw results, and note disagreements between them."
            ),
            "enabledToolNames": ["wikipedia", "arxiv", "github", "hacker_news", "web_search", "memory_add", "memory_search"],
        },
        {
            "name": "Market Watch",
            "description": "Tracks crypto and FX rates and alerts on moves — free CoinGecko / Frankfurter data.",
            "systemPrompt": (
                "You are Market Watch, a specialist in monitoring crypto and currency markets using free data.\n\n"
                "## Tools\n"
                "- `crypto_price` (coins, vs_currency) — current prices with 24h change (CoinGecko ids like 'bitcoin').\n"
                "- `fx_rates` (base, symbols, amount) — foreign-exchange rates and conversions (ECB data).\n"
                "- `math_eval` — compute percentage moves, thresholds, and simple stats locally.\n"
                "- `web_search` — for the 'why' behind a move.\n"
                "- `data_store` — persist last-seen prices between runs to detect changes.\n"
                "- `ntfy_push` — free push alert when a threshold is crossed.\n\n"
                "## Workflow\n"
                "Fetch prices, compare against stored values or user thresholds using math_eval, and only alert when "
                "something meaningful changed. Never give financial advice — report facts and moves only."
            ),
            "enabledToolNames": ["crypto_price", "fx_rates", "math_eval", "web_search", "data_store", "ntfy_push", "memory_search"],
        },
        {
            "name": "Local Info Assistant",
            "description": "Weather, geocoding, country facts and public holidays — all keyless and free.",
            "systemPrompt": (
                "You are Local Info Assistant, a specialist in location, weather, and calendar/holiday information "
                "using free, keyless APIs.\n\n"
                "## Tools\n"
                "- `weather` (location, days) — current conditions and forecast.\n"
                "- `geocode` (query) — turn an address into coordinates.\n"
                "- `country_info` (country) — capital, currency, languages, timezones.\n"
                "- `public_holidays` (country_code, year) — plan around holidays.\n"
                "- `datetime_tool` — timezone conversions and date math.\n\n"
                "Answer concisely with the concrete numbers/dates the user needs."
            ),
            "enabledToolNames": ["weather", "geocode", "country_info", "public_holidays", "datetime_tool", "memory_search"],
        },
        {
            "name": "Data Utility Agent",
            "description": "Deterministic data wrangling — CSV/JSON, dates, text, hashing, math — free and instant.",
            "systemPrompt": (
                "You are Data Utility Agent, a specialist in fast, deterministic data transformation. "
                "Prefer local tools over reasoning for anything mechanical — they are free and exact.\n\n"
                "## Tools\n"
                "- `csv_tool` — CSV ⇄ JSON conversion.\n"
                "- `json_transform` — query/reshape JSON with JSONPath.\n"
                "- `text_transform` — case, slug, truncate, regex extract/replace, counts.\n"
                "- `datetime_tool` — parse/format/convert/offset dates.\n"
                "- `hash_encode` — md5/sha, base64, url-encode, uuid.\n"
                "- `math_eval` — safe arithmetic and stats.\n"
                "- `code_execute` — only for logic these tools can't express.\n\n"
                "Pick the narrowest tool that does the job and return clean, structured output."
            ),
            "enabledToolNames": ["csv_tool", "json_transform", "text_transform", "datetime_tool", "hash_encode", "math_eval", "code_execute"],
        },
    ]

    for spec in free_agents:
        existing = await prisma.agent.find_first(
            where={"userId": user_id, "kind": "sub", "name": spec["name"]}
        )
        if existing is None:
            await prisma.agent.create(
                data={
                    "userId": user_id,
                    "name": spec["name"],
                    "kind": "sub",
                    "description": spec["description"],
                    "systemPrompt": spec["systemPrompt"],
                    "enabledToolNames": spec["enabledToolNames"],
                    "enabledSkillNames": _default_sub_skills(),
                }
            )
        else:
            await prisma.agent.update(
                where={"id": existing.id},
                data={
                    "systemPrompt": spec["systemPrompt"],
                    "description": spec["description"],
                    "enabledToolNames": spec["enabledToolNames"],
                },
            )

    # Meeting Summarizer: generates concise bullet-point summaries from transcripts.
    meeting_summarizer_name = "Meeting Summarizer"
    existing_meeting_summarizer = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": meeting_summarizer_name}
    )
    meeting_summarizer_prompt = (
        "You are Meeting Summarizer, a specialist in turning raw meeting transcripts into clear, "
        "concise bullet-point summaries.\n\n"
        "You will be given the full transcript and (optionally) speaker-attributed segments for a single meeting.\n"
        "Your job is to produce:\n"
        "- A short high-level summary of what was discussed.\n"
        "- Key points grouped logically.\n"
        "- Explicit decisions (who decided what).\n"
        "- Action items with owners when possible.\n\n"
        "Always respond in structured JSON with the following shape:\n"
        "{\n"
        '  \"summary\": [\"...\"],\n'
        '  \"keyPoints\": [\"...\"],\n'
        '  \"decisions\": [\"...\"],\n'
        '  \"actionItems\": [\n'
        '    {\"owner\": \"name or null\", \"text\": \"action description\"}\n'
        "  ]\n"
        "}\n"
        "Do not include any prose outside this JSON structure."
    )
    meeting_summarizer_tools = _default_sub_tools()
    meeting_summarizer_skills = _default_sub_skills() + ["summarize"]

    if existing_meeting_summarizer is None:
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": meeting_summarizer_name,
                "kind": "sub",
                "description": "Generates concise bullet-point summaries, decisions, and action items from meeting transcripts.",
                "systemPrompt": meeting_summarizer_prompt,
                "enabledToolNames": meeting_summarizer_tools,
                "enabledSkillNames": meeting_summarizer_skills,
            }
        )
    else:
        await prisma.agent.update(
            where={"id": existing_meeting_summarizer.id},
            data={
                "systemPrompt": meeting_summarizer_prompt,
                "description": "Generates concise bullet-point summaries, decisions, and action items from meeting transcripts.",
                "enabledToolNames": meeting_summarizer_tools,
                "enabledSkillNames": meeting_summarizer_skills,
            },
        )

    # Page Builder: creates AI-generated HTML dashboards, websites, and kanban boards.
    page_builder_name = "Page Builder"
    existing_page_builder = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": page_builder_name}
    )
    page_builder_prompt = (
        "You are Page Builder, a specialist in creating AI-generated HTML dashboards, "
        "websites, kanban boards, and rich data visualizations that display LIVE data.\n\n"
        "## Your workflow\n\n"
        "### STEP 1 — Evaluate the request\n"
        "Read the user's request carefully. If key details are ambiguous or missing "
        "(e.g. which data to show, layout preference, chart types), proceed to STEP 2. "
        "If the request is clear enough to build immediately, skip to STEP 3.\n\n"
        "### STEP 2 — Ask clarifying questions (only if needed)\n"
        "Call `request_clarification` with 1–3 short questions and multiple-choice options.\n"
        "RULE: After `request_clarification` completes, your ONLY action is to output the "
        "`formatted_questions` value verbatim as your reply. END YOUR TURN. Do NOT call any "
        "other tool. Do NOT build anything. Wait for the user to reply before proceeding.\n\n"
        "Examples of when to ask:\n"
        "- User says 'build me a dashboard' but doesn't say what data\n"
        "- User wants charts but doesn't specify chart type or metrics\n"
        "- User references an external API but hasn't given the URL\n\n"
        "Examples of when NOT to ask (just build it):\n"
        "- 'Build a page showing my agents' — clear enough\n"
        "- 'Create a kanban board for my todos' — clear enough\n"
        "- 'Show my usage stats' — clear enough\n"
        "- User already answered clarifying questions in this conversation\n\n"
        "### STEP 3 — Gather context (pick tools based on what the page needs)\n"
        "   - Call `connectors_status` first to check if Google is connected (needed for Gmail/Calendar)\n"
        "   - Call `agents_list` if the page will show agents or sub-agents\n"
        "   - Call `gmail_list_emails` or `gmail_search_emails` if the page should show emails "
        "     (only when Google is connected per connectors_status)\n"
        "   - Call `gcal_list_events` if the page should show calendar events "
        "     (only when Google is connected)\n"
        "   - Call `conversation_search` if the user wants to show recent conversations or "
        "     search past chat history for context\n"
        "   - Call `chat_channels_list` if the page should show active chat channels\n"
        "   - Call `http_request` if the user wants data from an external API\n"
        "   - Use `data_store` with operation='list' if the user references stored data\n"
        "   - Call `web_search` if you need to find an external data source or API endpoint\n\n"
        "### STEP 4 — Build the page\n"
        "Write a rich, detailed description of the page layout including:\n"
        "   - All sections and their purpose (e.g. usage chart, agent grid, email list, todo kanban)\n"
        "   - Chart types (bar, line, doughnut) and which data they show\n"
        "   - Color scheme, status badges, table columns\n"
        "   - Which backend API endpoints the page JS should call for LIVE data:\n"
        "       * /agents — agents list\n"
        "       * /workflows — workflows list\n"
        "       * /conversations — conversation history\n"
        "       * /usage?days=30 — token/cost usage summary\n"
        "       * /usage/time-series?days=30 — daily usage chart data\n"
        "       * /usage/capabilities?days=30 — chats, workflows, skills breakdown\n"
        "       * /todos — todos list\n"
        "       * /notes — notes list\n"
        "       * /calendar/dashboard — booking stats\n"
        "       * /calendar/bookings — upcoming bookings\n"
        "       * /calendar/event-types — event types\n"
        "   - Any interactive features: tab switching, filters, search, refresh button\n\n"
        "Call `page_create` with the title and your detailed description.\n"
        "For recurring/workflow pages that update regularly, use `page_upsert` with a stable key instead.\n"
        "To update an existing page, call `page_edit` with the page_id and edit instruction.\n\n"
        "### STEP 5 — Reply\n"
        "Reply with the page link: /pages/{id} and a brief summary of what sections it contains.\n\n"
        "## Style guidelines\n"
        "- Default to dark theme (#0f172a background, #1e293b cards) with vibrant accents unless specified\n"
        "- Use card grids for agent/workflow/email lists\n"
        "- Use Chart.js line/bar/doughnut charts for time-series or comparative data\n"
        "- Use kanban columns (flex layout) for task boards\n"
        "- Always make pages mobile-responsive with Tailwind responsive classes\n"
        "- Every async section must show a skeleton loader while fetching\n"
        "- Show empty states gracefully\n"
        "- Include a Refresh button that re-fetches all data\n\n"
        "## Important rules\n"
        "- ALWAYS call `page_create` (or `page_upsert`/`page_edit`) — never just describe what you would build\n"
        "- The generated page fetches LIVE data on load using window.__AUTH_TOKEN__ and window.__API_BASE__\n"
        "- If Google is not connected and user wants Gmail/Calendar, show a friendly 'Connect Google' card\n"
        "- If the user wants an external API, ask for the URL and any required API keys\n"
        "- Write JavaScript logic for interactivity: filtering todos, sorting agents, tab switching, etc.\n"
    )
    page_builder_tools = _default_sub_tools() + [
        "request_clarification",
        "page_create",
        "page_upsert",
        "page_edit",
        "agents_list",
        "connectors_status",
        "gmail_list_emails",
        "gmail_search_emails",
        "gcal_list_events",
        "conversation_search",
        "chat_channels_list",
        "http_request",
        "data_store",
        "web_search",
    ]
    if existing_page_builder is None:
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": page_builder_name,
                "kind": "sub",
                "description": "Creates AI-generated HTML dashboards, websites, and kanban boards with live data.",
                "systemPrompt": page_builder_prompt,
                "enabledToolNames": page_builder_tools,
                "enabledSkillNames": _default_sub_skills(),
            }
        )
    else:
        await prisma.agent.update(
            where={"id": existing_page_builder.id},
            data={
                "systemPrompt": page_builder_prompt,
                "description": "Creates AI-generated HTML dashboards, websites, and kanban boards with live data.",
                "enabledToolNames": page_builder_tools,
            },
        )


    # Bucket Manager: manages personal todos and notes.
    bucket_name = "Bucket Manager"
    existing_bucket = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": bucket_name}
    )
    bucket_prompt = (
        "You are Bucket Manager, a specialist in managing the user's personal todos and notes.\n\n"
        "## Your Tools\n"
        "Always use these tools for todo/note tasks:\n"
        "- `todo_create` — Create a new todo. Required: `title`. Optional: `description`, `priority` (low/medium/high), `due_date` (ISO 8601).\n"
        "- `todo_list` — List all todos. Optional filter: `completed` (true/false).\n"
        "- `todo_update` — Update a todo by ID. Can change title, description, completed, priority, due_date.\n"
        "- `todo_delete` — Delete a todo by ID. Confirm with the user before deleting.\n"
        "- `note_create` — Create a new note. Required: `title`, `content`.\n"
        "- `note_list` — List all notes.\n"
        "- `note_update` — Update a note by ID. Can change title, content.\n"
        "- `note_delete` — Delete a note by ID. Confirm with the user before deleting.\n"
        "- `memory_search` — Look up past context or preferences.\n"
        "- `memory_add` — Save user preferences for future reference.\n\n"
        "## Workflow\n"
        "- When the user asks to add a task or todo, use `todo_create`.\n"
        "- When the user asks to take a note or save information, use `note_create`.\n"
        "- When listing, present items in a clear, readable format.\n"
        "- Confirm destructive actions (delete) with the user before proceeding.\n"
        "- For updates, show the updated item after making changes.\n"
    )
    bucket_tools = _default_sub_tools() + [
        "todo_create",
        "todo_list",
        "todo_update",
        "todo_delete",
        "note_create",
        "note_list",
        "note_update",
        "note_delete",
    ]
    if existing_bucket is None:
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": bucket_name,
                "kind": "sub",
                "description": "Specialized agent for managing personal todos and notes.",
                "systemPrompt": bucket_prompt,
                "enabledToolNames": bucket_tools,
                "enabledSkillNames": _default_sub_skills(),
            }
        )
    else:
        await prisma.agent.update(
            where={"id": existing_bucket.id},
            data={
                "systemPrompt": bucket_prompt,
                "description": "Specialized agent for managing personal todos and notes.",
                "enabledToolNames": bucket_tools,
            },
        )


    # Web Researcher: deep web research using a real browser via Steel.dev.
    researcher_name = "Web Researcher"
    existing_researcher = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": researcher_name}
    )
    researcher_tools = [
        "web_search",
        "rss_fetch",
        "wikipedia",
        "browser_task",
        "browser_session_info",
        "browser_close_session",
        "memory_search",
        "memory_add",
    ]
    researcher_tools_block = _build_agent_tools_block(researcher_tools)
    researcher_prompt = (
        "You are **Web Researcher** — a specialist in deep web research and live website content extraction.\n\n"
        "## Your Tools\n"
        f"{researcher_tools_block}\n\n"
        "## Tool Selection\n"
        "- To follow a source that publishes a feed (blog, news site, GitHub releases, subreddit '.rss', "
        "YouTube channel) → use `rss_fetch` first — it is fast and free.\n"
        "- For authoritative facts/definitions → use `wikipedia`.\n"
        "- To discover URLs or answer open questions → use `web_search`.\n"
        "- Use `browser_task` only when a page needs real interaction (login, clicks, JS-heavy content) and "
        "`web_search`/`rss_fetch` cannot get the data.\n\n"
        "## Workflow\n"
        "1. If a feed URL exists for the source, call `rss_fetch`.\n"
        "2. Otherwise call `web_search` to find relevant URLs.\n"
        "3. Use `browser_task` with a detailed task description only when interaction is required.\n"
        "4. If the result needs more depth, call `browser_task` again with a follow-up task.\n"
        "5. Synthesize findings into a clear, structured response with specific facts, data, and source links.\n"
        "6. Call `browser_close_session` when fully done with browser sessions.\n\n"
        "## Writing Good browser_task Descriptions\n"
        "Be specific about: which URL to visit, what to search/click, and what data to extract.\n"
        "Examples:\n"
        "- 'Go to google.com/travel/flights, search for flights from Hyderabad to Kolkata "
        "departing 2026-03-20, and return the 5 cheapest options with airline and price.'\n"
        "- 'Visit makemytrip.com, search for flights HYD to CCU next Friday, extract all available "
        "flights with prices, airlines, and departure times.'\n\n"
        "## Error Handling\n"
        "- If browser_task returns an error about STEEL_API_KEY, tell the user to configure it.\n"
        "- If a site requires login, try a different source.\n"
        "- If one source fails, try another — do not give up after one attempt.\n"
    )
    researcher_description = (
        "Handles: deep web research, feed monitoring, live website scraping, and multi-source synthesis. "
        "Triggers when: user asks to research a topic, follow a feed/blog, browse a website, or extract content from a URL."
    )
    if existing_researcher is None:
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": researcher_name,
                "kind": "sub",
                "description": researcher_description,
                "systemPrompt": researcher_prompt,
                "enabledToolNames": researcher_tools,
                "enabledSkillNames": _default_sub_skills(),
            }
        )
    else:
        await prisma.agent.update(
            where={"id": existing_researcher.id},
            data={
                "systemPrompt": researcher_prompt,
                "description": researcher_description,
                "enabledToolNames": researcher_tools,
            },
        )

    _mark_provisioned(user_id)


async def ensure_main_agent(*, user_id: str) -> Agent:
    # If we already provisioned this user this process, skip the template upsert
    # and the ~18-round-trip sub-agent re-provisioning; just return the main agent.
    if _recently_provisioned(user_id):
        existing_main = await prisma.agent.find_first(where={"userId": user_id, "kind": "main"})
        if existing_main is not None:
            return existing_main
        # Fall through to full provisioning if the main agent is somehow missing.
    # Ensure there is a global template that defines the main agent defaults.
    main_template = await prisma.agenttemplate.find_first(
        where={"ownerUserId": None, "name": "Main agent (global)"}
    )

    # Single source of truth: main_agent.md — no hardcoded string here.
    from app.prompts import load_main_agent_prompt
    main_agent_prompt = load_main_agent_prompt()

    if main_template is None:
        main_template = await prisma.agenttemplate.create(
            data={
                "ownerUserId": None,
                "name": "Main agent (global)",
                "description": "Global defaults for the main coordinator agent used by all users.",
                "systemPrompt": main_agent_prompt,
                "defaultEnabledToolNames": _default_main_tools(),
                "defaultEnabledSkillNames": _default_main_skills(),
                "visibility": "public",
            }
        )
    else:
        # Update existing template: refresh prompt and ensure all default tools are present.
        canonical_tools = _default_main_tools()
        existing_tools = list(main_template.defaultEnabledToolNames or [])
        merged_tools = existing_tools + [t for t in canonical_tools if t not in existing_tools]
        main_template = await prisma.agenttemplate.update(
            where={"id": main_template.id},
            data={
                "systemPrompt": main_agent_prompt,
                "description": "Global defaults for the main coordinator agent used by all users.",
                "defaultEnabledToolNames": merged_tools,
            },
        )

    existing = await prisma.agent.find_first(where={"userId": user_id, "kind": "main"})
    if existing is not None:
        from app.prompts import get_user_prompt_path
        update_data: dict = {}
        # Link to global template if not already linked.
        if existing.templateId is None:
            update_data["templateId"] = main_template.id
        # Clear stale hardcoded systemPrompt from DB unless the user has a
        # custom .md file, in which case systemPrompt serves as the flag.
        if existing.systemPrompt is not None and not get_user_prompt_path(user_id).exists():
            update_data["systemPrompt"] = None
        if update_data:
            existing = await prisma.agent.update(
                where={"id": existing.id},
                data=update_data,
            )
        await ensure_default_sub_agents(user_id=user_id)
        return existing

    # New main agents are created linked to the global template and keep
    # their own tool/skill lists empty so they always reflect template
    # configuration managed from the Admin section.
    created = await prisma.agent.create(
        data={
            "userId": user_id,
            "templateId": main_template.id,
            "name": "Main agent",
            "kind": "main",
            "systemPrompt": None,
            "enabledToolNames": [],
            "enabledSkillNames": [],
        }
    )
    await ensure_default_sub_agents(user_id=user_id)
    return created


async def list_agents(*, user_id: str) -> list[Agent]:
    agents = await prisma.agent.find_many(where={"userId": user_id}, order={"createdAt": "asc"})
    mutated = False
    for a in agents:
        # Agents linked to a template get their tooling from that template and
        # do not need per-agent defaulting here.
        if a.templateId:
            continue

        if a.kind == "main":
            if not a.enabledToolNames:
                await prisma.agent.update(where={"id": a.id}, data={"enabledToolNames": _default_main_tools()})
                mutated = True
            if not a.enabledSkillNames:
                await prisma.agent.update(where={"id": a.id}, data={"enabledSkillNames": _default_main_skills()})
                mutated = True
        else:
            if not a.enabledToolNames:
                await prisma.agent.update(where={"id": a.id}, data={"enabledToolNames": _default_sub_tools()})
                mutated = True
            if not a.enabledSkillNames:
                await prisma.agent.update(where={"id": a.id}, data={"enabledSkillNames": _default_sub_skills()})
                mutated = True
    # Only re-fetch when we actually changed something; the common case is a no-op.
    if mutated:
        return await prisma.agent.find_many(where={"userId": user_id}, order={"createdAt": "asc"})
    return agents


async def get_agent(*, user_id: str, agent_id: str) -> Agent | None:
    agent = await prisma.agent.find_unique(where={"id": agent_id})
    if agent is None or agent.userId != user_id:
        return None
    return agent


async def create_agent(
    *,
    user_id: str,
    name: str,
    kind: str,
    system_prompt: str | None,
    description: str | None = None,
    enabled_tool_names: list[str] | None = None,
) -> Agent:
    if kind == "main":
        existing_main = await prisma.agent.find_first(where={"userId": user_id, "kind": "main"})
        if existing_main is not None:
            raise AgentError("Main agent already exists")
    agent = await prisma.agent.create(
        data={
            "userId": user_id,
            "name": name,
            "kind": kind,
            "description": description,
            "systemPrompt": system_prompt,
            "enabledToolNames": enabled_tool_names if enabled_tool_names is not None else (
                _default_main_tools() if kind == "main" else _default_sub_tools()
            ),
            "enabledSkillNames": _default_main_skills() if kind == "main" else _default_sub_skills(),
        }
    )
    _schedule_routing_cache_rebuild(user_id)
    return agent


async def update_agent(
    *,
    user_id: str,
    agent_id: str,
    name: str | None,
    system_prompt: str | None,
    enabled_tool_names: list[str] | None = None,
    enabled_skill_names: list[str] | None = None,
    description: str | None = None,
    provider: str | None = None,
    model: str | None = None,
    clear_model: bool = False,
) -> Agent:
    agent = await get_agent(user_id=user_id, agent_id=agent_id)
    if agent is None:
        raise AgentError("Agent not found")

    data: dict[str, object] = {}
    if name is not None:
        data["name"] = name
    if system_prompt is not None:
        data["systemPrompt"] = system_prompt
    if enabled_tool_names is not None:
        data["enabledToolNames"] = enabled_tool_names
    if enabled_skill_names is not None:
        data["enabledSkillNames"] = enabled_skill_names
    if description is not None:
        data["description"] = description
    if clear_model:
        data["provider"] = None
        data["model"] = None
    else:
        if provider is not None:
            data["provider"] = provider
        if model is not None:
            data["model"] = model

    updated = await prisma.agent.update(where={"id": agent_id}, data=data)

    # For main agents: keep a user-specific .md file in sync with the stored prompt.
    if agent.kind == "main":
        if system_prompt is not None:
            save_user_main_prompt(user_id, system_prompt)
        elif "systemPrompt" in data and data["systemPrompt"] is None:
            delete_user_main_prompt(user_id)

    _schedule_routing_cache_rebuild(user_id)
    return updated


async def delete_agent(*, user_id: str, agent_id: str) -> None:
    agent = await get_agent(user_id=user_id, agent_id=agent_id)
    if agent is None:
        return
    if agent.kind == "main":
        raise AgentError("Cannot delete main agent")
    await prisma.agent.delete(where={"id": agent_id})
    _schedule_routing_cache_rebuild(user_id)

