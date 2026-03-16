from __future__ import annotations

import json
import logging
from typing import Any, AsyncGenerator

from app.db.client import prisma
from app.tools.types import ToolContext

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _strip_fences(raw: str) -> str:
    raw = raw.strip()
    for fence in ("```json", "```"):
        if raw.startswith(fence):
            raw = raw[len(fence):]
    if raw.endswith("```"):
        raw = raw[:-3]
    return raw.strip()


def _fix_llm_json(raw: str) -> str:
    """Strip markdown fences, sanitize control chars, and remove trailing commas."""
    import re
    raw = _strip_fences(raw)
    raw = _sanitize_json_control_chars(raw)
    # Remove trailing commas before } or ] (LLMs often produce these)
    raw = re.sub(r",\s*([}\]])", r"\1", raw)
    return raw


def _sanitize_json_control_chars(raw: str) -> str:
    result: list[str] = []
    in_string = False
    escape_next = False
    _escape_map = {"\n": "\\n", "\r": "\\r", "\t": "\\t", "\b": "\\b", "\f": "\\f"}
    for ch in raw:
        if escape_next:
            result.append(ch)
            escape_next = False
        elif ch == "\\":
            result.append(ch)
            escape_next = True
        elif ch == '"':
            in_string = not in_string
            result.append(ch)
        elif in_string and ord(ch) < 0x20:
            result.append(_escape_map.get(ch, f"\\u{ord(ch):04x}"))
        else:
            result.append(ch)
    return "".join(result)


async def _llm_call(
    *,
    user_id: str,
    system_prompt: str,
    user_msg: str,
    reason: str = "social_build",
) -> str:
    from langchain_core.messages import HumanMessage, SystemMessage

    from app.llm.langgraph.model import build_chat_model, resolve_provider_model
    from app.llm.langgraph.usage_tracker import RunUsageTracker
    from app.services.usage_service import log_usage

    usage = RunUsageTracker()
    provider, model_name = resolve_provider_model(config=None)
    model = build_chat_model(
        streaming=False,
        callbacks=[usage.handler(provider=provider, model=model_name)],
    )
    response = await model.ainvoke(
        [SystemMessage(content=system_prompt), HumanMessage(content=user_msg)]
    )
    raw: str = response.content if hasattr(response, "content") else str(response)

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
                reason=reason,
            )
    except Exception:
        logger.exception("Failed to log token usage for social_build")

    return raw


# ---------------------------------------------------------------------------
# Full tool catalog — names + descriptions used verbatim in prompts
# ---------------------------------------------------------------------------

TOOL_CATALOG = """
=== WEB & RESEARCH ===
• serper_search(query, num_results, search_type) — Google search via Serper. Returns titles, URLs, snippets. Use for any web lookup or research.
• web_search(query) — Basic web search.
• firecrawl_scrape(url, formats, only_main_content) — Scrape a URL to clean markdown. Handles JS-rendered pages.
• firecrawl_crawl(url, max_pages) — Crawl a full website up to max_pages.

=== HTTP / API CALLS ===
• http_request(url, method, headers, body) — Make any HTTP request (GET/POST/PUT/DELETE/PATCH). Use this when no dedicated tool exists for an API. ALWAYS prefer a dedicated tool first (gmail, gcal, etc.).

=== EMAIL ===
• gmail_send_email(to, subject, body, cc, bcc) — Send email via connected Gmail account.
• gmail_list_emails(query, max_results) — List emails from Gmail inbox.
• gmail_get_email(message_id) — Get a specific Gmail message.
• gmail_search_emails(query, max_results) — Search Gmail messages.
• send_email_from_app(to, subject, body) — Send email using the app's built-in sender (no Gmail OAuth needed).

=== GOOGLE CALENDAR ===
• gcal_create_event(title, start, end, description, location) — Create a Google Calendar event.
• gcal_list_events(time_min, time_max, max_results) — List upcoming calendar events.
• gcal_get_event(event_id) — Get a specific event.
• gcal_update_event(event_id, ...) — Update an existing event.
• gcal_delete_event(event_id) — Delete an event.

=== MEMORY ===
• memory_add(content, tags) — Store a persistent memory for the user.
• memory_search(query, limit) — Semantic search over stored memories.
• memory_delete(memory_id) — Remove a memory.

=== NOTIFICATIONS (use these to report results — ALWAYS add at least one) ===
• telegram_send_message(channel_id, text) — Send a Telegram message to a configured channel. Requires a ChatChannel of kind "telegram". HIGHEST PRIORITY notification method when Telegram is configured.
• in_app_notification(title, body, link_url) — Send an in-app notification that appears in the Notifications page. Always available — use as fallback when Telegram is not configured.
• notification_send(channel, message, webhookUrl) — Send to Slack (channel="slack"), Discord (channel="discord"), or a custom webhook.
• send_email_from_app(to, subject, body) — Email notification via app SMTP.

=== WORKFLOWS ===
• workflow_build(description) — AI-powered workflow creation from natural language.
• workflow_run(workflow_id, variables) — Run an existing workflow.
• workflow_list() — List all workflows.
• workflow_update(workflow_id, ...) — Update a workflow.

=== AGENTS ===
• agents_create(name, kind, system_prompt, enabled_tool_names) — Create a new sub-agent.
• agents_list() — List all agents.
• agents_update(agent_id, ...) — Update an agent.

=== SCHEDULING ===
• cron_create(name, cron_expression, prompt, agent_id) — Create a scheduled job.
• cron_list() — List all cron jobs.
• cron_delete(cron_id) — Delete a cron job.

=== CODE & SHELL ===
• shell_exec(command) — Execute bash commands in a sandbox. Use for data processing or when no dedicated tool exists. Avoid if a dedicated tool can do the job.
• code_execute(code, language) — Run Python/JS code in a sandbox.

=== DATA & STORAGE ===
• data_store(operation, namespace, key, value) — Persistent key-value store per user.
• json_transform(data, expression) — Transform JSON using jq-style expressions.
• file_read(path) — Read a file from sandbox.
• file_write(path, content) — Write a file to sandbox.
• pdf_extract(url_or_path) — Extract text from a PDF.
• image_describe(url_or_path) — Describe an image using vision.

=== CONTENT ===
• page_create(title, content) — Create a rich-text page/doc.
• page_edit(page_id, content) — Edit an existing page.
• note_create(title, content) — Create a note.
• note_list() — List all notes.
• todo_create(title, priority, due_date) — Create a todo item.
• todo_list() — List todos.

=== PLATFORM STATUS ===
• chat_channels_list() — List configured chat channels (Telegram, Discord, etc.).
• connectors_status() — Check if Google/Gmail/Calendar OAuth is connected.
"""

# Flat list of tool names for agent enabledToolNames validation
AVAILABLE_TOOL_NAMES = [
    "serper_search", "web_search", "firecrawl_scrape", "firecrawl_crawl",
    "http_request",
    "gmail_send_email", "gmail_list_emails", "gmail_get_email", "gmail_search_emails",
    "send_email_from_app",
    "gcal_create_event", "gcal_list_events", "gcal_get_event", "gcal_update_event", "gcal_delete_event",
    "memory_add", "memory_search", "memory_delete",
    "telegram_send_message", "in_app_notification", "notification_send",
    "workflow_build", "workflow_run", "workflow_list", "workflow_update",
    "agents_create", "agents_list", "agents_update",
    "cron_create", "cron_list", "cron_delete",
    "shell_exec", "code_execute",
    "data_store", "json_transform", "file_read", "file_write",
    "pdf_extract", "image_describe",
    "page_create", "page_edit", "note_create", "note_list",
    "todo_create", "todo_list",
    "chat_channels_list", "connectors_status",
]


async def _get_telegram_channels(user_id: str) -> list[dict[str, str]]:
    """Return list of {id, displayName} for the user's Telegram ChatChannels."""
    try:
        channels = await prisma.chatchannel.find_many(
            where={"userId": user_id, "kind": "telegram"}
        )
        return [{"id": c.id, "name": getattr(c, "displayName", None) or c.id} for c in channels]
    except Exception:
        return []


# ---------------------------------------------------------------------------
# Step 1: Analyze post URL
# ---------------------------------------------------------------------------

async def analyze_post(
    *,
    admin_user_id: str,
    url: str,
    manual_post_text: str | None = None,
) -> dict[str, Any]:
    """Scrape URL, analyze content, optionally do web research."""
    from app.tools.builtin.scraping_tools import (
        FirecrawlScrapeInput,
        FirecrawlScrapeTool,
        SerperSearchInput,
        SerperSearchTool,
    )

    ctx = ToolContext(user_id=admin_user_id, agent_id=None, conversation_id=None)

    # If admin pasted the post text directly, skip scraping entirely
    if manual_post_text and len(manual_post_text.strip()) > 20:
        post_content = manual_post_text.strip()
        title = ""
        scrape_warning = False
        scrape_warning_reason = None
        # Jump straight to LLM analysis
        user_msg = f"Post URL: {url}\n\nPost content (provided directly by user):\n\n{post_content[:4000]}"
        system_prompt = """You are a technical analyst for an AI automation platform. You will receive content of a social media post describing something someone built or wants to build with AI agents or automation.

Your job:
1. Identify what automation, agent, or workflow is being described (2-4 sentences).
2. List the external platforms/services/APIs mentioned or implied (e.g. Slack, Gmail, Notion, Stripe, Linear, Twitter).
3. Determine if web research is needed to understand the platform APIs better.
4. If research is needed, generate 1-2 targeted search queries.

Return ONLY valid JSON with no markdown fences:
{
  "analysis": "<2-4 sentence summary of what should be built>",
  "detected_platforms": ["Platform1", "Platform2"],
  "needs_research": true|false,
  "research_queries": ["query 1"]
}"""
        raw = await _llm_call(user_id=admin_user_id, system_prompt=system_prompt, user_msg=user_msg)
        try:
            parsed = json.loads(_fix_llm_json(raw))
        except (json.JSONDecodeError, ValueError):
            parsed = {"analysis": f"Building an automation from: {url}", "detected_platforms": [], "needs_research": False, "research_queries": []}

        analysis = parsed.get("analysis", "")
        detected_platforms = parsed.get("detected_platforms", [])
        needs_research = bool(parsed.get("needs_research", False))
        research_queries = parsed.get("research_queries", [])
        research_snippets: list[str] = []
        if needs_research and research_queries:
            from app.tools.builtin.scraping_tools import SerperSearchInput, SerperSearchTool
            for query in research_queries[:2]:
                try:
                    sr = await SerperSearchTool().run(ctx, SerperSearchInput(query=query, num_results=3, search_type="search"))
                    for item in sr.get("results", [])[:3]:
                        research_snippets.append(f"{item.get('title', '')} — {item.get('snippet', '')}")
                except Exception:
                    pass
        return {
            "analysis": analysis, "post_content": post_content, "title": title,
            "detected_platforms": detected_platforms, "needs_research": needs_research,
            "research_snippets": research_snippets, "scrape_warning": False, "scrape_error": None,
        }

    # Keywords that indicate the scraped page is not the actual post content
    _BAD_CONTENT_SIGNALS = [
        "rate limit", "too many requests", "sign in to", "log in to",
        "create an account", "javascript is disabled", "enable javascript",
        "access denied", "403 forbidden", "404 not found", "captcha",
        "please verify", "robot", "suspicious activity",
    ]

    def _is_bad_content(text: str) -> bool:
        lower = text.lower()
        return any(sig in lower for sig in _BAD_CONTENT_SIGNALS)

    # 1. Attempt Firecrawl scrape
    scrape_result = await FirecrawlScrapeTool().run(
        ctx, FirecrawlScrapeInput(url=url, formats=["markdown"], only_main_content=True)
    )

    post_content: str = str(scrape_result.get("markdown", ""))
    title: str = str(scrape_result.get("title", ""))
    scrape_error = scrape_result.get("error")
    scrape_warning = False
    scrape_warning_reason: str | None = None

    # Detect failed or blocked scrape
    scrape_failed = (
        bool(scrape_error)
        or not post_content
        or len(post_content) < 80
        or _is_bad_content(post_content)
    )

    if scrape_failed:
        scrape_warning = True
        scrape_warning_reason = (
            str(scrape_error) if scrape_error
            else "Scraping was blocked (login wall / rate limit). Using web search as fallback."
        )
        logger.warning("Firecrawl scrape failed for %s: %s", url, scrape_warning_reason)

        # 2. Fallback: use Serper to search for the URL and gather context
        try:
            search_result = await SerperSearchTool().run(
                ctx,
                SerperSearchInput(query=url, num_results=5, search_type="search"),
            )
            snippets = [
                f"{r.get('title', '')} — {r.get('snippet', '')}"
                for r in search_result.get("results", [])[:5]
            ]
            post_content = "\n\n".join(snippets) if snippets else f"URL: {url}"

            # Also try a direct title search if we have nothing good
            if not snippets:
                search_result2 = await SerperSearchTool().run(
                    ctx,
                    SerperSearchInput(query=f"site:{url.split('/')[2]} {url}", num_results=3, search_type="search"),
                )
                snippets2 = [
                    f"{r.get('title', '')} — {r.get('snippet', '')}"
                    for r in search_result2.get("results", [])[:3]
                ]
                post_content = "\n\n".join(snippets2) if snippets2 else f"URL: {url}"
        except Exception:
            logger.exception("Serper fallback also failed for %s", url)
            post_content = f"URL: {url}"

    # 2. LLM analysis pass
    system_prompt = """You are a technical analyst for an AI automation platform. You will receive scraped content of a social media post or web page describing something someone built or wants to build with AI agents or automation.

Your job:
1. Identify what automation, agent, or workflow is being described (2-4 sentences).
2. List the external platforms/services/APIs mentioned or implied (e.g. Slack, Gmail, Notion, Stripe, Linear, Twitter).
3. Determine if web research is needed to understand the platform APIs better.
4. If research is needed, generate 1-2 targeted search queries.

Return ONLY valid JSON with no markdown fences:
{
  "analysis": "<2-4 sentence summary of what should be built>",
  "detected_platforms": ["Platform1", "Platform2"],
  "needs_research": true|false,
  "research_queries": ["query 1"]
}

Rules:
- Be specific. If the post says "build a Slack bot that summarizes emails", say exactly that.
- detected_platforms: only list services requiring API integration.
- research_queries: max 2, only if needs_research is true. Format: "<PlatformName> API integration tutorial".
- If the content is too short or unclear, still produce a best-effort analysis."""

    user_msg = f"Post title: {title}\n\nPost content:\n\n{post_content[:4000]}"

    raw = await _llm_call(
        user_id=admin_user_id,
        system_prompt=system_prompt,
        user_msg=user_msg,
        reason="social_build",
    )

    try:
        parsed = json.loads(_fix_llm_json(raw))
    except (json.JSONDecodeError, ValueError):
        parsed = {
            "analysis": f"Building an automation based on: {title or url}",
            "detected_platforms": [],
            "needs_research": False,
            "research_queries": [],
        }

    analysis: str = parsed.get("analysis", "")
    detected_platforms: list[str] = parsed.get("detected_platforms", [])
    needs_research: bool = bool(parsed.get("needs_research", False))
    research_queries: list[str] = parsed.get("research_queries", [])

    # 3. Optional web research
    research_snippets: list[str] = []
    if needs_research and research_queries:
        for query in research_queries[:2]:
            try:
                search_result = await SerperSearchTool().run(
                    ctx,
                    SerperSearchInput(query=query, num_results=3, search_type="search"),
                )
                for item in search_result.get("results", [])[:3]:
                    snippet = f"{item.get('title', '')} — {item.get('snippet', '')}"
                    research_snippets.append(snippet)
            except Exception:
                logger.exception("Serper search failed for query: %s", query)

    return {
        "analysis": analysis,
        "post_content": post_content,
        "title": title,
        "detected_platforms": detected_platforms,
        "needs_research": needs_research,
        "research_snippets": research_snippets,
        "scrape_warning": scrape_warning,
        "scrape_error": scrape_warning_reason or (str(scrape_error) if scrape_error else None),
    }


# ---------------------------------------------------------------------------
# Step 2: Generate clarifying questions
# ---------------------------------------------------------------------------

async def generate_questions(
    *,
    admin_user_id: str,
    analysis: str,
    post_content: str,
    research_snippets: list[str] | None = None,
) -> list[dict[str, Any]]:
    """LLM generates 3-5 targeted questions specific to what is being built."""
    snippets_text = "\n".join(research_snippets or []) or "None"

    system_prompt = """You are helping configure an automation build. Ask ONLY questions whose answers will directly change how the workflow or agent is built.

DO NOT ask generic questions like "workflow vs agent" or "what platform" if those are already obvious from the analysis.
DO ask about things that are genuinely unclear and matter for implementation — e.g. which specific data to use, what the output should be, when to trigger it, where to send results.

Return ONLY valid JSON with no markdown fences:
{"questions": [{"text": "question text", "options": ["Option A", "Option B", "Other"]}]}

Rules:
1. Each question must be specific to THIS automation — not a generic template question.
   Good: "Which emails should be summarized?" with ["All unread", "From a specific sender", "With a specific label", "Other"]
   Bad: "What platform do you want to use?" — too vague
2. 3 questions maximum. Ask fewer if fewer are needed.
3. Questions should cover: data source/input, output destination/format, trigger timing — but ONLY when genuinely unclear.
4. Options must be short (max 6 words), concrete, and specific to this use case.
5. Last option of every question MUST be "Other".
6. If something is already clear from the post, DO NOT ask about it again."""

    user_msg = f"What is being built:\n{analysis}\n\nOriginal post:\n{post_content[:2000]}\n\nResearch:\n{snippets_text}"

    raw = await _llm_call(
        user_id=admin_user_id,
        system_prompt=system_prompt,
        user_msg=user_msg,
        reason="social_build",
    )

    try:
        parsed = json.loads(_fix_llm_json(raw))
        questions_raw = parsed.get("questions", [])
        result = []
        for q in questions_raw:
            if isinstance(q, dict) and "text" in q and "options" in q and isinstance(q["options"], list):
                opts = [o for o in q["options"] if o != "Other"]
                opts.append("Other")
                result.append({"text": q["text"], "options": opts})
        return result if result else _fallback_questions()
    except (json.JSONDecodeError, KeyError, ValueError):
        return _fallback_questions()


def _fallback_questions() -> list[dict[str, Any]]:
    return [
        {
            "text": "When should this run?",
            "options": ["Manually (on demand)", "Every morning", "Every hour", "Other"],
        },
        {
            "text": "Where should results be sent?",
            "options": ["In-app notification", "Email", "Other"],
        },
    ]


# ---------------------------------------------------------------------------
# Step 3: Generate build plan
# ---------------------------------------------------------------------------

async def generate_plan(
    *,
    admin_user_id: str,
    analysis: str,
    post_content: str,
    questions: list[dict[str, Any]],
    answers: list[str],
    research_snippets: list[str] | None = None,
    target_user_id: str | None = None,
) -> dict[str, Any]:
    """LLM generates plan_markdown + plan_json (BuildPlanJSON)."""

    q_and_a = "\n".join(
        f"Q: {q['text']}\nA: {answers[i] if i < len(answers) else 'Other'}"
        for i, q in enumerate(questions)
    )

    uid = target_user_id or admin_user_id
    telegram_channels = await _get_telegram_channels(uid)
    if telegram_channels:
        notification_guidance = (
            f'Telegram is configured. Use telegram_send_message with channel_id="{telegram_channels[0]["id"]}" '
            f"for messaging notifications. Otherwise use in_app_notification."
        )
    else:
        notification_guidance = (
            "Telegram is NOT configured. Use in_app_notification for any notification step."
        )

    # Look up main agent
    main_agent_info = ""
    try:
        main_agent = await prisma.agent.find_first(where={"userId": uid, "kind": "main"})
        if main_agent:
            main_agent_info = (
                f'The user has an existing main agent named "{main_agent.name}" (id: "{main_agent.id}"). '
                f'Prefer referencing it for agent_call nodes instead of creating a new agent, '
                f'unless the task specifically needs a new dedicated sub-agent.'
            )
    except Exception:
        pass

    # Web research: search for APIs/services mentioned in analysis
    web_research: list[str] = list(research_snippets or [])
    try:
        from app.tools.builtin.scraping_tools import SerperSearchInput, SerperSearchTool
        ctx = ToolContext(user_id=admin_user_id, agent_id=None, conversation_id=None)

        # Extract platform names from analysis for targeted API searches
        research_prompt_sys = """Extract up to 3 external service/API names from the text that would need API integration.
Return ONLY a JSON array of short search queries like:
["ServiceName API integration guide", "ServiceName webhook docs"]
Return [] if nothing needs research."""
        research_raw = await _llm_call(
            user_id=admin_user_id,
            system_prompt=research_prompt_sys,
            user_msg=f"Analysis: {analysis}\nQ&A: {q_and_a}",
            reason="social_build",
        )
        try:
            research_queries = json.loads(_fix_llm_json(research_raw))
            if isinstance(research_queries, list):
                for query in research_queries[:3]:
                    try:
                        sr = await SerperSearchTool().run(ctx, SerperSearchInput(query=str(query), num_results=3, search_type="search"))
                        for item in sr.get("results", [])[:3]:
                            web_research.append(f"{item.get('title', '')} — {item.get('snippet', '')}")
                    except Exception:
                        pass
        except Exception:
            pass
    except Exception:
        pass

    web_research_text = "\n".join(web_research[:15]) if web_research else "None"

    system_prompt = f"""You are a workflow planner for an AI automation platform. Your goal is a MINIMAL, working workflow — use the fewest nodes, agents, and tools that get the job done.

{main_agent_info}

NOTIFICATION: {notification_guidance}

TOOL CATALOG (available tool_call tools):
{TOOL_CATALOG}

OUTPUT: Return ONLY valid JSON with no markdown fences:
{{
  "plan_markdown": "<2-4 paragraph human-readable explanation of what will be built, which tools it uses, what trigger, what outputs>",
  "plan_json": {{
    "summary": "<one sentence>",
    "workflow_name": "<short descriptive name, 3-5 words>",
    "trigger_type": "manual" | "cron",
    "cron_expression": "<cron string or null>",
    "workflow_description": "<Step-by-step spec for the AI workflow builder. List every node in order: node type (tool_call/agent_call/condition/api_call), what it does, which tool or agent it uses, and how its output feeds the next step. Include the trigger and the final notification. Be specific about tool names and data flow.>"
  }}
}}

RULES:
1. MINIMAL FIRST — use the fewest nodes possible. Prefer tool_call nodes over agent_call nodes. Only add an agent_call when reasoning/summarisation is genuinely needed that a tool cannot provide.
2. Combine steps where possible — one tool_call can search AND return results; there is no need to split into two nodes.
3. Prefer the main agent over creating new sub-agents. Only specify a new sub-agent if the task is clearly specialised and cannot be handled by the main agent.
4. Avoid redundant fetch/store steps — only persist data if a later step actually needs it from storage.
5. The Q&A answers MUST directly shape the workflow_description (trigger, tools, outputs).
6. NEVER include raw JSON in notification bodies — always plain English summaries.
7. Agents must respond with plain English/markdown, never raw JSON.
8. Use tools from the catalog above. Only fall back to api_call if no catalog tool covers the need."""

    user_msg = f"""What to build:
{analysis}

User answers to clarifying questions:
{q_and_a}

Web research (API docs, service info):
{web_research_text}

Original post (truncated):
{post_content[:1000]}"""

    raw = await _llm_call(
        user_id=admin_user_id,
        system_prompt=system_prompt,
        user_msg=user_msg,
        reason="social_build",
    )

    try:
        parsed = json.loads(_fix_llm_json(raw))
        plan_json = parsed.get("plan_json", {})
        if not isinstance(plan_json, dict) or "workflow_description" not in plan_json:
            raise ValueError("plan_json missing workflow_description")
        return {
            "plan_markdown": parsed.get("plan_markdown", ""),
            "plan_json": plan_json,
        }
    except (json.JSONDecodeError, ValueError) as exc:
        logger.exception("Failed to parse plan JSON: %s", exc)
        raise ValueError(f"LLM returned invalid plan: {exc}") from exc


# ---------------------------------------------------------------------------
# Step 4: Refine plan
# ---------------------------------------------------------------------------

async def refine_plan(
    *,
    admin_user_id: str,
    plan_markdown: str,
    plan_json: dict[str, Any],
    feedback: str,
    target_user_id: str | None = None,
) -> dict[str, Any]:
    """LLM revises plan based on admin feedback."""
    uid = target_user_id or admin_user_id
    telegram_channels = await _get_telegram_channels(uid)
    telegram_context = (
        "TELEGRAM CONFIGURED: " + ", ".join(f'channel_id="{c["id"]}" ({c["name"]})' for c in telegram_channels)
        if telegram_channels else "Telegram: not configured."
    )

    refine_main_agent_ctx = ""
    try:
        main_agent = await prisma.agent.find_first(where={"userId": uid, "kind": "main"})
        if main_agent:
            refine_main_agent_ctx = (
                f'EXISTING MAIN AGENT: "{main_agent.name}" id="{main_agent.id}". '
                f'Prefer using it in agent_call nodes over creating new agents.'
            )
    except Exception:
        pass

    system_prompt = f"""You are revising an existing workflow build plan based on admin feedback. Only change what the feedback asks for.

{telegram_context}
{refine_main_agent_ctx}

TOOL CATALOG:
{TOOL_CATALOG}

RULES:
1. Only change what the feedback specifically requests.
2. Keep workflow_description detailed and step-by-step.
3. Agent system prompts must produce plain English output, never raw JSON.
4. Never include raw JSON in notification bodies.

Return ONLY valid JSON with no markdown fences:
{{
  "plan_markdown": "<updated markdown>",
  "plan_json": {{
    "summary": "<one sentence>",
    "workflow_name": "<name>",
    "trigger_type": "manual" | "cron",
    "cron_expression": "<cron or null>",
    "workflow_description": "<updated detailed description>"
  }}
}}"""

    user_msg = f"""Current plan (markdown):
{plan_markdown}

Current plan (JSON):
{json.dumps(plan_json, indent=2)}

Admin feedback: {feedback}"""

    raw = await _llm_call(
        user_id=admin_user_id,
        system_prompt=system_prompt,
        user_msg=user_msg,
        reason="social_build",
    )

    try:
        parsed = json.loads(_fix_llm_json(raw))
        new_plan_json = parsed.get("plan_json", plan_json)
        return {
            "plan_markdown": parsed.get("plan_markdown", plan_markdown),
            "plan_json": new_plan_json,
        }
    except (json.JSONDecodeError, ValueError) as exc:
        logger.exception("Failed to parse refined plan JSON: %s", exc)
        raise ValueError(f"LLM returned invalid refined plan: {exc}") from exc


# ---------------------------------------------------------------------------
# Step 5: Execute plan (SSE streaming)
# ---------------------------------------------------------------------------

def _repair_graph(graph: dict[str, Any]) -> dict[str, Any]:
    """If the LLM produced multiple disconnected start nodes, keep only the first
    and redirect its orphan edges so the graph stays connected."""
    nodes: list[dict] = graph.get("nodes", [])
    edges: list[dict] = graph.get("edges", [])

    start_nodes = [n for n in nodes if n.get("type") == "start"]
    if len(start_nodes) <= 1:
        return graph

    # Keep the first start node; remove the rest
    keeper = start_nodes[0]
    remove_ids = {n["id"] for n in start_nodes[1:]}

    # Find what the extra start nodes connected to
    rerouted_targets: list[str] = []
    kept_edges: list[dict] = []
    for e in edges:
        if e.get("source") in remove_ids:
            rerouted_targets.append(e["target"])
        elif e.get("target") in remove_ids:
            pass  # drop incoming edges to removed starts
        else:
            kept_edges.append(e)

    # Add edges from keeper to the rerouted targets (avoid duplicates)
    existing_targets = {e["target"] for e in kept_edges if e.get("source") == keeper["id"]}
    for tgt in rerouted_targets:
        if tgt not in existing_targets and tgt not in remove_ids:
            kept_edges.append({"id": f"e-{keeper['id']}-{tgt}", "source": keeper["id"], "target": tgt})
            existing_targets.add(tgt)

    kept_nodes = [n for n in nodes if n["id"] not in remove_ids]
    return {**graph, "nodes": kept_nodes, "edges": kept_edges}


async def execute_plan(
    *,
    admin_user_id: str,
    target_user_id: str,
    plan_json: dict[str, Any],
) -> AsyncGenerator[dict[str, Any], None]:
    """Create workflow directly: create_workflow + ai_edit_workflow. Yields SSE event dicts."""
    from app.services.workflow_service import WorkflowError, ai_edit_workflow, create_workflow

    workflow_name = plan_json.get("workflow_name", "Generated Workflow")
    workflow_description = plan_json.get("workflow_description", "")
    trigger_type = plan_json.get("trigger_type", "manual")
    cron_expression = plan_json.get("cron_expression") or None

    if not workflow_description:
        yield {"type": "error", "message": "Plan is missing workflow_description."}
        return

    yield {"type": "workflow_start", "name": workflow_name}
    yield {"type": "progress", "message": f'Creating workflow record "{workflow_name}"...'}

    try:
        # Step 1: create empty workflow record
        wf = await create_workflow(
            user_id=target_user_id,
            name=workflow_name,
            graph={"nodes": [], "edges": []},
            trigger_type=trigger_type,
            cron_expression=cron_expression,
        )
        wf_id: str = wf.id
        yield {"type": "progress", "message": "Running AI to build workflow nodes and edges..."}

        # Step 2: build the instruction — append single-graph constraint to prevent dual starts
        instruction = (
            f"{workflow_description}\n\n"
            "GRAPH CONSTRAINT: The graph MUST have EXACTLY ONE start node. "
            "All steps must be connected in a single graph flowing from that one start node. "
            "Do NOT produce multiple disconnected subgraphs."
        )

        try:
            await ai_edit_workflow(
                user_id=target_user_id,
                workflow_id=wf_id,
                instruction=instruction,
            )
            yield {"type": "progress", "message": "AI nodes generated. Validating graph structure..."}

            # Step 3: repair graph if multiple start nodes slipped through
            updated_wf = await prisma.workflow.find_unique(where={"id": wf_id})
            if updated_wf and updated_wf.graph:
                raw_graph = updated_wf.graph
                if isinstance(raw_graph, str):
                    try:
                        raw_graph = json.loads(raw_graph)
                    except Exception:
                        raw_graph = None
                if isinstance(raw_graph, dict):
                    fixed = _repair_graph(raw_graph)
                    start_count = sum(1 for n in fixed.get("nodes", []) if n.get("type") == "start")
                    if start_count != sum(1 for n in raw_graph.get("nodes", []) if n.get("type") == "start"):
                        await prisma.workflow.update(
                            where={"id": wf_id},
                            data={"graph": json.dumps(fixed)},
                        )
                        yield {"type": "progress", "message": "Graph repaired: merged multiple start nodes into one."}

            yield {"type": "progress", "message": "Workflow built successfully."}
        except Exception as ai_exc:
            logger.warning("ai_edit_workflow failed (non-fatal): %s", ai_exc)
            yield {"type": "progress", "message": f"Warning: AI node generation had an issue — workflow skeleton saved. ({ai_exc})"}

        workflow_url = f"/workflows?id={wf_id}"
        yield {
            "type": "workflow_done",
            "name": workflow_name,
            "workflowId": wf_id,
            "workflowUrl": workflow_url,
        }
        yield {
            "type": "build_complete",
            "createdAgentIds": [],
            "createdWorkflowId": wf_id,
            "workflowUrl": workflow_url,
        }
    except WorkflowError as exc:
        yield {"type": "error", "message": f"Failed to create workflow: {exc}"}
    except Exception as exc:
        logger.exception("Failed to build workflow '%s'", workflow_name)
        yield {"type": "error", "message": f"Failed to build workflow: {exc}"}
