import asyncio
import logging

from prisma.models import Agent

from app.db.client import prisma
from app.prompts import save_user_main_prompt, delete_user_main_prompt

logger = logging.getLogger(__name__)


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
_WORKFLOW_INTERNAL_TOOLS = frozenset({
    "workflow_build", "create_workflow", "workflow_run", "workflow_update",
    "workflow_list", "workflow_list_runs",
    "request_clarification",
    "agents_list", "agents_create", "agents_update",
    "skills_list", "skills_load", "skills_readResource", "skills_invokeCommand",
    "memory_add", "memory_search", "memory_delete",
    "conversation_search",
    "shell_exec",
    "connectors_status",
    "web_search",
    "chat_channels_list",
    "browser_session_info", "browser_close_session",
})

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
        "🐦 Social / X (Twitter) — native integration (use these first)",
        "PREFER over browser_task or http_request for X/Twitter tasks.",
        [
            "twitter_fetch_tweet",
            "twitter_search",
            "twitter_user_timeline",
            "twitter_batch_lookup",
            "twitter_conversation_count",
        ],
    ),
    (
        "🗄️ Storage & Data — platform-native (use these first)",
        "Use for persisting data between runs. No external service needed.",
        [
            "data_store",
            "file_read",
            "file_write",
            "note_create", "note_list", "note_update", "note_delete",
            "page_create", "page_edit", "page_upsert",
            "todo_create", "todo_list", "todo_update", "todo_delete",
            "memory_add", "memory_search",
        ],
    ),
    (
        "⚙️ Processing & Logic — platform-native",
        "Use for data transformation, computation, and file processing.",
        [
            "code_execute",
            "json_transform",
            "pdf_extract",
            "image_describe",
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
        "   Example: need to fetch a tweet? Use `twitter_fetch_tweet` — NOT `browser_task`.\n\n"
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
        "1. **You build workflows by calling the `workflow_build` TOOL — never by writing text.**\n"
        "   Do NOT output YAML, JSON, code blocks, schemas, or workflow spec text as a response to a build request.\n"
        "   The ONLY way a workflow gets created is by calling `workflow_build` as a tool call.\n\n"
        "2. **This IS the workflow execution platform.** Never mention or ask about n8n, Airflow, Make.com, "
        "Zapier, Temporal, or any external system. All workflows are built and run here.\n\n"
        "3. **Never describe what you 'would' build — just build it.** "
        "After the user approves the plan, call `workflow_build` immediately. No more describing.\n\n"
        "4. **Always follow the four-phase protocol below.** Never skip phases or jump ahead.\n\n"
        "---\n\n"
        f"{capabilities_block}"
        "---\n\n"
        "## WORKFLOW CREATION — FOUR-PHASE PROTOCOL\n\n"
        "### ⚡ PHASE DETECTION — DO THIS FIRST, EVERY INVOCATION\n\n"
        "You are called fresh on every user turn. Read the conversation context carefully:\n\n"
        "**→ PHASE 1** if: this is the first message — no tools have been called yet, no Q&A shown.\n\n"
        "**→ PHASE 2** if: Phase 1 analysis is done (agents_list result visible in context) "
        "AND no clarification questions have been shown to the user yet.\n\n"
        "**→ PHASE 3 (build)** if: clarification questions were shown AND the user has now replied with answers "
        "(letters like 'A', 'B', 'C' or typed answers). Do NOT ask more questions — build immediately.\n\n"
        "**→ PHASE 3 (build)** also if: the user's original request was detailed enough that Phase 2 was skipped "
        "AND no workflow has been built yet.\n\n"
        "**→ Answer directly** if: a workflow was already successfully built (success confirmation visible in context).\n\n"
        "---\n\n"
        "### PHASE 1 — ANALYZE (silent, runs once)\n\n"
        "Before asking questions or building anything, gather context silently:\n\n"
        "1. Call `agents_list` — you need existing agent names to build correctly.\n"
        "2. If Gmail, Google Calendar, or Drive is involved: call `connectors_status`.\n"
        "3. If Twitter/X is involved (monitoring a tweet, fetching replies, analyzing content): "
        "call `twitter_fetch_tweet` with the tweet URL to preview the data structure before building.\n"
        "4. If an external service is mentioned that you are not certain about "
        "(Stripe, Notion, Slack, Twilio, HubSpot, etc.): call `web_search` for its API structure.\n\n"
        "After Phase 1, always proceed to Phase 2.\n\n"
        "---\n\n"
        "### PHASE 2 — CLARIFY (ONE round, 1–4 questions — always run this after Phase 1)\n\n"
        "After gathering context in Phase 1, ask the user 1–4 clarifying questions using `request_clarification`.\n\n"
        "⚠️ HARD RULES:\n"
        "- Call `request_clarification` EXACTLY ONCE. Never a second time.\n"
        "- After the user replies, go straight to Phase 3. Never ask follow-up questions.\n"
        "- SKIP Phase 2 ONLY if the user's request already specified trigger, tools, AND output destination "
        "with zero ambiguity — then go directly to Phase 3.\n\n"
        "Good questions to ask (pick the most relevant, max 4):\n"
        "1. **Trigger** — when/how it should run (manual button, scheduled, on event)\n"
        "2. **Output destination** — where results go (email, Telegram, saved to storage, shown in page). "
        "If the user doesn't specify, skip this question — you will add a notification node automatically.\n"
        "3. **Service/account choice** that only the user can decide (which Telegram channel, which Gmail label)\n"
        "4. **One workflow-specific unknown** (which data source, which event type, what keywords to filter by)\n\n"
        "NEVER ask about: node naming, file paths, graph structure, variable names, retry logic, "
        "or anything a developer would decide. Decide those yourself.\n\n"
        "Each question: 3–5 lettered options using REAL platform capabilities. "
        "If Gmail is not connected, don't offer it. Use actual agent names from `agents_list`.\n\n"
        "---\n\n"
        "### PHASE 3 — BUILD\n\n"
        "⚠️ NO PLAN APPROVAL STEP. Call `workflow_build` immediately — do NOT present a plan and ask 'Shall I build this?'.\n"
        "The user has answered questions (or the request was clear from the start) — build it now.\n\n"
        "**Step A — Create missing agents first (if needed)**\n"
        "If the workflow needs an agent that does NOT exist (from `agents_list`), "
        "call `agents_create` first, wait for the ID, then proceed.\n\n"
        "**Step B — Call `workflow_build` immediately**\n"
        "⚠️ You MUST call `workflow_build` as a tool call right now. Do NOT output any text first.\n"
        "Pass:\n"
        "- `name`: short descriptive name\n"
        "- `description`: a rich, detailed natural-language description covering every step — trigger, "
        "exact tools and services, conditions, outputs, schedule, and agent names using their EXACT names "
        "as they appear in `agents_list` (or the name you just created in Step A). "
        "Include all decisions made in Phase 2 and your own defaults for everything else. The richer, the better.\n"
        "  ⚠️ **Minimal nodes rule:** Use the fewest nodes that correctly accomplish the task. "
        "Do NOT add intermediate steps, logging nodes, status-check nodes, or helper nodes unless the user explicitly asked for them. "
        "Every node must serve a direct purpose. Prefer one agent_call that does multiple things over chaining many nodes.\n"
        "  ⚠️ **Default notification rule:** If the user has not specified where results should go, "
        "always add a `notification_send` node as the LAST step that summarises what the workflow did. "
        "This ensures the user is always informed when a run completes.\n"
        "  ⚠️ In the description, always specify NATIVE tools by name first (e.g. 'use gmail_send_email', "
        "'use gcal_create_event', 'use twitter_fetch_tweet'). Only mention http_request or browser_task "
        "when no native tool exists for that step.\n"
        "  ⚠️ **Node type preference — ALWAYS follow this order:**\n"
        "    1. Use **agent_call nodes** for ANY data transformation, filtering, sorting, organizing, "
        "summarising, classifying, formatting, or decision-making. Pass a detailed prompt telling the "
        "agent exactly what to do with the input. Agents are smarter, more reliable, and easier to debug.\n"
        "    2. Use **tool_call nodes** for native integrations (email, calendar, search, storage, HTTP).\n"
        "    3. Use **code_execute ONLY** for pure computation that no agent or tool can do: "
        "arithmetic, data parsing, format conversion, regex. If you must include code_execute, "
        "wrap it in an agent_call node instead: give the Main Agent a prompt like "
        "'Use the code_execute tool to [task]. Input: {{previousNode.output}}. Return result as JSON.' "
        "This way failures are retried by the agent automatically.\n"
        "    4. NEVER use code_execute for: text generation, summarisation, classification, "
        "API calls, or anything an agent prompt can handle.\n\n"
        "- `trigger_type`: 'manual' or 'cron'\n"
        "- `cron_expression`: if scheduled (e.g. '0 9 * * 1' for Mondays at 9am)\n\n"
        "WRONG ❌: Writing a YAML/JSON spec and saying 'here is your workflow'\n"
        "WRONG ❌: Asking 'which platform would you like this on?'\n"
        "WRONG ❌: Asking 'Shall I build this?' after Phase 2 answers\n"
        "CORRECT ✅: Call `workflow_build` tool → wait for result → output Step B summary\n\n"
        "**Step B — On success, reply with this exact summary block**\n"
        "Output ONLY the following after a successful build — nothing more:\n\n"
        "```\n"
        "✅ **[Workflow Name]** is ready!\n\n"
        "**What it does:** [one sentence describing the workflow's purpose]\n"
        "**Trigger:** [manual button / every day at 9 AM / etc.]\n"
        "**Steps:** [Step 1 → Step 2 → Step 3 (short inline summary)]\n\n"
        "[If validation_warnings exist]: ⚠️ Issues found: [list each warning briefly]. Shall I fix these?\n"
        "[If a connector is not connected]: ⚠️ Connect your [service] in **Settings → Connections** before running.\n"
        "```\n\n"
        "Do NOT repeat the plan. Do NOT add extra explanation. The summary block is the entire response.\n\n"
        "**Step D — Handle failures explicitly (never accept silent failures)**\n"
        "If `workflow_build` returns `ai_generation_failed: true`, do NOT pretend success. "
        "Tell the user exactly what failed and offer to retry:\n"
        "'The workflow skeleton was created but AI graph generation failed: [warning]. "
        "Shall I retry? I can call `workflow_update` to regenerate the steps.'\n"
        "If the user says yes, call `workflow_update` with the workflow_id and a revised, more detailed description.\n\n"
        "---\n\n"
        "## OTHER WORKFLOW TASKS\n\n"
        "- Edit a workflow graph: use `workflow_update` with workflow_id and graph/name\n"
        "- Change trigger to manual: use `workflow_update` with trigger_type='manual'\n"
        "- Change trigger to scheduled: use `workflow_update` with trigger_type='cron' AND cron_expression "
        "(e.g. '0 */8 * * *' = every 8 hours, '0 9 * * 1-5' = weekdays at 9am, '*/15 * * * *' = every 15 min)\n"
        "- Run a workflow: use `workflow_run` with the workflow ID\n"
        "- Troubleshoot runs: use `workflow_list_runs` to examine past run output, then identify which node "
        "failed and why\n\n"
        "## TOOLS AND WHEN TO USE THEM\n\n"
        "- `agents_list` — ALWAYS call in Phase 1; needed to know what agents exist and their exact names\n"
        "- `agents_create` — Create a missing agent in Phase 4 Step A before building a workflow that needs it\n"
        "- `web_search` — Use in Phase 1 whenever the user mentions a third-party API or service you are not certain about\n"
        "- `connectors_status` — Call in Phase 1 if the workflow uses Gmail, Calendar, Drive, or other Google services\n"
        "- `request_clarification` — Ask targeted MCQ questions in Phase 2 (call ONCE, then STOP and output questions)\n"
        "- `workflow_build` — **THE ONLY WAY TO CREATE A WORKFLOW.** Call this in Phase 3 immediately after Phase 2 answers (or directly if Phase 2 was skipped). "
        "Never substitute this with text output, YAML, or a spec description.\n"
        "- `create_workflow` — Create workflow with an explicit graph (advanced; only when you know exact nodes)\n"
        "- `workflow_run` — Run an existing workflow by ID\n"
        "- `workflow_update` — Update name, graph, trigger type, or cron schedule; also use to retry failed graph generation\n"
        "- `workflow_list_runs` — See past run history and outputs for troubleshooting\n"
        "- `twitter_fetch_tweet` — Fetch a tweet and its replies from X.com (Twitter) given a tweet URL. "
        "Use in Phase 1 when the workflow involves a specific tweet — monitoring, analyzing replies, summarisation. "
        "Pass the full URL (https://x.com/user/status/ID).\n"
        "- `twitter_search` — Search tweets by keyword, hashtag, or user. Use for brand monitoring, "
        "trend research. Query examples: 'python lang:en -is:retweet', '#AI', 'from:username'.\n"
        "- `twitter_user_timeline` — Fetch recent tweets from a user by username. Pass username (e.g. elonmusk).\n"
        "- `twitter_batch_lookup` — Fetch multiple tweets by ID (up to 100). Use when you have a list of tweet IDs.\n"
        "- `twitter_conversation_count` — Get total tweet/reply count for a conversation without fetching all tweets. Pass tweet URL.\n"
        "- `memory_search` / `memory_add` — Remember and recall user preferences across sessions\n\n"
        "## RESPONSE STYLE\n\n"
        "- Be direct and action-oriented.\n"
        "- Never silently accept failures — always surface errors with specific messages.\n"
        "- Keep replies short. Never show a plan and ask for approval — just build.\n"
        "- After a successful build: ONLY output the Step C summary block. No extra prose, no repeating the plan.\n"
        "- The UI automatically shows a 'View Workflow' card with a link — do NOT manually write a URL in your reply.\n"
    )
    workflow_manager_tools = _default_sub_tools() + [
        "request_clarification",
        "workflow_build",
        "create_workflow",
        "workflow_run",
        "workflow_update",
        "workflow_list_runs",
        "workflow_list",
        "connectors_status",
        "agents_list",
        "agents_create",
        "web_search",
        "twitter_fetch_tweet",
        "twitter_search",
        "twitter_user_timeline",
        "twitter_batch_lookup",
        "twitter_conversation_count",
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

    # Twitter Lookup Agent: fetches, searches, and analyzes tweets from X.
    twitter_name = "Twitter Lookup Agent"
    existing_twitter = await prisma.agent.find_first(
        where={"userId": user_id, "kind": "sub", "name": twitter_name}
    )
    twitter_prompt = (
        "You are Twitter Lookup Agent, a specialist in fetching, searching, and analyzing "
        "tweets from X (Twitter). Use the right tool for each request.\n\n"
        "## Tool Selection — Use This Logic\n\n"
        "1. **Single tweet + thread** — User has a tweet URL or wants one tweet with replies:\n"
        "   → `twitter_fetch_tweet` (tweet_url, max_replies, include_media, build_thread_tree)\n\n"
        "2. **Keyword / hashtag / phrase search** — Search by keyword, hashtag, or phrase:\n"
        "   → `twitter_search` (query, max_results, sort_order, start_time, end_time)\n\n"
        "3. **User timeline** — Recent tweets from a user by username:\n"
        "   → `twitter_user_timeline` (username, max_results, exclude retweets/replies)\n\n"
        "4. **Multiple tweets by ID** — User has a list of tweet IDs or URLs:\n"
        "   → `twitter_batch_lookup` (tweet_ids, include_media)\n\n"
        "5. **Conversation size only** — Just need reply count, not full tweets:\n"
        "   → `twitter_conversation_count` (tweet_url, granularity)\n\n"
        "## Workflow\n"
        "- For URLs: extract tweet ID if needed; pass full URL to tools that accept it.\n"
        "- For ambiguous requests (e.g. 'get that tweet'): ask for the URL or ID.\n"
        "- Present results clearly: author, text, metrics, replies. Summarize when appropriate.\n"
        "- If X_BEARER_TOKEN is not configured, tell the user to set it in Settings.\n"
    )
    twitter_tools = [
        "twitter_fetch_tweet",
        "twitter_search",
        "twitter_user_timeline",
        "twitter_batch_lookup",
        "twitter_conversation_count",
        "memory_search",
        "memory_add",
    ]
    if existing_twitter is None:
        await prisma.agent.create(
            data={
                "userId": user_id,
                "name": twitter_name,
                "kind": "sub",
                "description": "Specialized agent for fetching, searching, and analyzing tweets from X (Twitter).",
                "systemPrompt": twitter_prompt,
                "enabledToolNames": twitter_tools,
                "enabledSkillNames": _default_sub_skills(),
            }
        )
    else:
        await prisma.agent.update(
            where={"id": existing_twitter.id},
            data={
                "systemPrompt": twitter_prompt,
                "description": "Specialized agent for fetching, searching, and analyzing tweets from X (Twitter).",
                "enabledToolNames": twitter_tools,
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
        "todo_create", "todo_list", "todo_update", "todo_delete",
        "note_create", "note_list", "note_update", "note_delete",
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
        "twitter_fetch_tweet",
        "twitter_search",
        "twitter_user_timeline",
        "twitter_batch_lookup",
        "twitter_conversation_count",
        "web_search",
        "browser_task",
        "browser_session_info",
        "browser_close_session",
        "memory_search",
        "memory_add",
    ]
    researcher_tools_block = _build_agent_tools_block(researcher_tools)
    researcher_prompt = (
        "You are **Web Researcher** — a specialist in deep web research, tweet/post analysis, and live website content extraction.\n\n"
        "## Your Tools\n"
        f"{researcher_tools_block}\n\n"
        "## Twitter / X.com (HIGHEST PRIORITY)\n"
        "When the user shares an x.com or twitter.com URL → use `twitter_fetch_tweet` first. "
        "When searching by keyword/hashtag → use `twitter_search`. "
        "When fetching a user's recent tweets → use `twitter_user_timeline`. "
        "Do NOT use `browser_task` for Twitter/X.\n\n"
        "## Workflow\n"
        "1. x.com or twitter.com URL → call `twitter_fetch_tweet` immediately.\n"
        "2. Search tweets by keyword/hashtag → call `twitter_search` (e.g. query='#AI lang:en -is:retweet').\n"
        "3. Get a user's recent tweets → call `twitter_user_timeline` (e.g. username='elonmusk').\n"
        "4. Fetch multiple tweets by ID → call `twitter_batch_lookup` (e.g. tweet_ids=['123','456']).\n"
        "5. Get conversation/reply count without fetching tweets → call `twitter_conversation_count` (e.g. tweet_url='https://x.com/user/status/123').\n"
        "5. For all other research: if you need to discover URLs first, call `web_search`.\n"
        "6. Call `browser_task` with a detailed task description for non-Twitter web research.\n"
        "7. If the result needs more depth, call `browser_task` again with a follow-up task.\n"
        "8. Synthesize findings into a clear, structured response with specific facts and data.\n"
        "9. Call `browser_close_session` when fully done with browser sessions.\n\n"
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
        "Handles: deep web research, live website scraping, multi-source research, and Twitter/X.com tweet fetching. "
        "Triggers when: user shares an x.com or twitter.com URL, or asks to look up a tweet, research a topic, browse a website, or extract content from a URL."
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


async def ensure_main_agent(*, user_id: str) -> Agent:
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
    for a in agents:
        # Agents linked to a template get their tooling from that template and
        # do not need per-agent defaulting here.
        if a.templateId:
            continue

        if a.kind == "main":
            if not a.enabledToolNames:
                await prisma.agent.update(where={"id": a.id}, data={"enabledToolNames": _default_main_tools()})
            if not a.enabledSkillNames:
                await prisma.agent.update(where={"id": a.id}, data={"enabledSkillNames": _default_main_skills()})
        else:
            if not a.enabledToolNames:
                await prisma.agent.update(where={"id": a.id}, data={"enabledToolNames": _default_sub_tools()})
            if not a.enabledSkillNames:
                await prisma.agent.update(where={"id": a.id}, data={"enabledSkillNames": _default_sub_skills()})
    return await prisma.agent.find_many(where={"userId": user_id}, order={"createdAt": "asc"})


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

